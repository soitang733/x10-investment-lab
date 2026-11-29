"""SSI V3 pipeline adapter reusing X10's original preparation, strategy and backtest engines."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import unicodedata
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_RUNTIME = ROOT / ".runtime" / "pipeline-python"
SSI_RUNTIME = ROOT / ".runtime" / "ssi-v3-python"
for runtime_dir in (SSI_RUNTIME, PIPELINE_RUNTIME):
    if runtime_dir.is_dir() and str(runtime_dir) not in sys.path:
        sys.path.insert(0, str(runtime_dir))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

import backtest_engine
import daily_data_pipeline
import prepare_analysis_data
import strategy_engine
import validate_analysis_data
import vn_stock_scraper_complete as scraper

VN = ZoneInfo("Asia/Ho_Chi_Minh")
LOG = logging.getLogger("x10web.ssi_pipeline")
DEFAULT_SEED_RAW = Path(r"D:\dtata - Copy (2)\scraper_output")
CORE_DEEP_SYMBOLS = frozenset({"VNINDEX", "FPT", "SSI", "VCB"})


def register_ssi_sources() -> None:
    """Register SSI and SSI-rescaled series in-memory without modifying original ZIP files."""
    import importlib
    import pyarrow
    import pandas.compat
    if getattr(pandas.compat, "pa_version_under14p1", False) and int(pyarrow.__version__.split(".")[0]) >= 15:
        pandas.compat.pa_version_under14p1 = False
        importlib.reload(pandas.core.arrays.arrow.extension_types) if "pandas.core.arrays.arrow.extension_types" in sys.modules else None
    scraper.SOURCE_ADJUSTED_PRICE_SOURCES = frozenset(
        scraper.SOURCE_ADJUSTED_PRICE_SOURCES | {"ssi", "dnse_ssi_adjusted"}
    )
    daily_data_pipeline.SOURCE_PRIORITY["SSI"] = -10
    daily_data_pipeline.SOURCE_PRIORITY["DNSE_SSI_ADJUSTED"] = 5
    prepare_analysis_data.SOURCE_PRIORITY["SSI"] = -10
    prepare_analysis_data.SOURCE_PRIORITY["DNSE_SSI_ADJUSTED"] = 5


register_ssi_sources()


def _ascii(text: str) -> str:
    folded = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in folded if not unicodedata.combining(ch)).replace("đ", "d").replace("Đ", "D").lower()


def _parse_vn_number(token: str) -> float | None:
    cleaned = token.strip().replace(" ", "")
    if not cleaned:
        return None
    if "." in cleaned and "," not in cleaned and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", cleaned):
        cleaned = cleaned.replace(".", "")
    elif "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    else:
        cleaned = cleaned.replace(",", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def seed_raw_dir(raw_dir: Path, seed_dir: Path | None = None) -> int:
    """Copy missing raw mirror files from an existing local archive without touching seed_dir."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    if seed_dir is None or not seed_dir.is_dir():
        return 0
    copied = 0
    for item in seed_dir.iterdir():
        target = raw_dir / item.name
        if item.is_file():
            if not target.exists():
                shutil.copy2(item, target)
                copied += 1
        elif item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            for child in item.iterdir():
                dest = target / child.name
                if child.is_file() and not dest.exists():
                    shutil.copy2(child, dest)
                    copied += 1
    return copied


def ssi_bars_to_frame(
    symbol: str,
    bars: list[Any],
    fetched_at: str,
    *,
    now_vn: datetime | None = None,
    strict: bool = True,
) -> pd.DataFrame:
    """Convert SSI V3 OHLCData bars (already VND/share & source-adjusted) to TA_COLUMNS."""
    symbol = symbol.strip().upper()
    current_vn = (now_vn or datetime.now(VN)).astimezone(VN)
    today_str = current_vn.date().isoformat()
    cutoff_today = current_vn.hour < 16
    rows: list[dict[str, Any]] = []
    for bar in bars:
        raw_date = str(getattr(bar, "trading_date", "") or "").replace("/", "-")[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
            if strict:
                raise ValueError(f"Invalid SSI trading date for {symbol}: {raw_date!r}")
            continue
        if raw_date > today_str or (cutoff_today and raw_date == today_str):
            continue
        try:
            o = float(getattr(bar, "open_price"))
            h = float(getattr(bar, "high_price"))
            l = float(getattr(bar, "low_price"))
            c = float(getattr(bar, "close_price"))
            vol = float(getattr(bar, "volume", 0) or 0)
            val_raw = getattr(bar, "value", None)
            val = float(val_raw) if val_raw is not None else float("nan")
        except (TypeError, ValueError) as exc:
            if strict:
                raise ValueError(f"Non-numeric SSI OHLC for {symbol} on {raw_date}") from exc
            continue
        nums = (o, h, l, c, vol)
        if not all(math.isfinite(x) for x in nums) or min(o, h, l, c) <= 0 or vol < 0:
            if strict:
                raise ValueError(f"Invalid SSI OHLC values for {symbol} on {raw_date}")
            continue
        if l > min(o, c) or h < max(o, c):
            if strict:
                raise ValueError(f"Inconsistent SSI OHLC bounds for {symbol} on {raw_date}")
            continue
        has_exact_val = math.isfinite(val) and val > 0
        trading_value = round(val, 2) if has_exact_val else round(c * vol, 2)
        rows.append({
            "ticker": symbol,
            "date": raw_date,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "adjusted_open": o,
            "adjusted_high": h,
            "adjusted_low": l,
            "adjusted_close": c,
            "volume": int(round(vol)) if float(vol).is_integer() else vol,
            "trading_value": trading_value,
            "trading_value_is_estimated": not has_exact_val,
            "adjustment_status": "SOURCE_ADJUSTED",
            "adjustment_source": "SSI",
            "source": "SSI",
            "fetched_at": fetched_at,
            "data_version": 1,
            "row_checksum": None,
            "dnse_checksum": pd.NA,
        })
    if not rows:
        return scraper.empty_frame(scraper.TA_COLUMNS)
    frame = pd.DataFrame(rows)
    frame = frame.sort_values("date").drop_duplicates(["ticker", "date"], keep="last").reset_index(drop=True)
    return daily_data_pipeline.ensure_lineage(scraper.ensure_columns(frame, scraper.TA_COLUMNS), fetched_at)


def ssi_actions_to_frame(actions: list[Any]) -> pd.DataFrame:
    """Convert SSI V3 CorporateAction records to X10's CA_COLUMNS schema."""
    records: list[dict[str, Any]] = []
    for item in actions:
        sym = str(getattr(item, "symbol", "") or "").strip().upper()
        exright = str(getattr(item, "exright_date", "") or "").replace("/", "-")[:10]
        ratio_text = str(getattr(item, "ratio", "") or "").strip()
        title = str(getattr(item, "event_title", "") or "")
        desc = _ascii(title)
        if not sym or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", exright):
            continue
        if not ratio_text and not any(k in desc for k in ("co tuc", "thuong", "quyen mua", "tach", "dividend", "bonus", "rights", "split")):
            continue
        row: dict[str, Any] = {
            "ticker": sym,
            "ex_date": exright,
            "action_type": None,
            "cash_dividend": None,
            "stock_ratio": None,
            "split_ratio": None,
            "rights_ratio": None,
            "rights_price": None,
            "source": "SSI",
        }
        if "bang tien" in desc or "cash dividend" in desc:
            row["action_type"] = "cash_dividend"
            m = re.search(r"([0-9][0-9.,]*)\s*(?:dong|vnd|d/)", desc)
            row["cash_dividend"] = _parse_vn_number(m.group(1)) if m else None
        elif "tach co phieu" in desc or "stock split" in desc:
            row["action_type"] = "stock_split"
            row["split_ratio"] = _parse_vn_number(ratio_text)
        elif "quyen mua" in desc or "co dong hien huu" in desc or "rights issue" in desc:
            row["action_type"] = "rights_issue"
            pair = re.search(r"ty le\s*([0-9.,]+)\s*[:/]\s*([0-9.,]+)", desc)
            if pair:
                base, add = _parse_vn_number(pair.group(1)), _parse_vn_number(pair.group(2))
                row["rights_ratio"] = round(add / base, 6) if base and add else None
            else:
                pct = re.search(r"([0-9.,]+)\s*%", desc)
                row["rights_ratio"] = round((_parse_vn_number(pct.group(1)) or 0) / 100.0, 6) if pct else _parse_vn_number(ratio_text)
            pm = re.search(r"gia\s*([0-9][0-9.,]*)", desc)
            row["rights_price"] = _parse_vn_number(pm.group(1)) if pm else None
        elif "tra co tuc" in desc and ("co phieu" in desc or "stock dividend" in desc):
            row["action_type"] = "stock_dividend"
            pct = re.search(r"([0-9.,]+)\s*%", desc)
            row["stock_ratio"] = round((_parse_vn_number(pct.group(1)) or 0) / 100.0, 6) if pct else _parse_vn_number(ratio_text)
        elif "co phieu thuong" in desc or "bonus" in desc or "phat hanh co phieu" in desc:
            row["action_type"] = "bonus_shares" if "thuong" in desc or "bonus" in desc else "capital_increase"
            pct = re.search(r"([0-9.,]+)\s*%", desc)
            if pct:
                row["stock_ratio"] = round((_parse_vn_number(pct.group(1)) or 0) / 100.0, 6)
            else:
                pair = re.search(r"ty le\s*([0-9.,]+)\s*[:/]\s*([0-9.,]+)", desc)
                if pair:
                    base, add = _parse_vn_number(pair.group(1)), _parse_vn_number(pair.group(2))
                    row["stock_ratio"] = round(add / base, 6) if base and add else None
                else:
                    row["stock_ratio"] = _parse_vn_number(ratio_text)
        if row["action_type"] is None:
            continue
        records.append(row)
    if not records:
        return scraper.empty_frame(scraper.CA_COLUMNS)
    frame = pd.DataFrame(records, columns=scraper.CA_COLUMNS)
    return frame.drop_duplicates(["ticker", "ex_date", "action_type", "cash_dividend", "stock_ratio", "rights_ratio"], keep="last").sort_values(["ticker", "ex_date"]).reset_index(drop=True)


class HistoryAlignmentError(ValueError):
    """History cannot be rebased reliably; caller must refetch before publishing."""


def merge_ssi_into_existing(
    existing_df: pd.DataFrame,
    ssi_df: pd.DataFrame,
    fetched_at: str,
    *,
    tolerance: float = 0.005,
) -> tuple[pd.DataFrame, bool, float]:
    """Merge SSI adjusted bars into existing TA history without boundary step-jumps."""
    if ssi_df.empty:
        return existing_df, False, 1.0
    if existing_df.empty:
        return daily_data_pipeline.merge_prices(existing_df, ssi_df), False, 1.0

    old = daily_data_pipeline.ensure_lineage(existing_df, fetched_at).copy()
    new = daily_data_pipeline.ensure_lineage(ssi_df, fetched_at).copy()
    old_map = old.set_index("date")["adjusted_close"] if "adjusted_close" in old else old.set_index("date")["close"]
    old_close = old.set_index("date")["close"]
    common_dates = sorted(set(old["date"]).intersection(set(new["date"])))

    ratios: list[float] = []
    new_close_map = new.set_index("date")["close"]
    for dt in common_dates[:30]:
        prev_val = pd.to_numeric(old_map.get(dt), errors="coerce")
        if not pd.notna(prev_val) or prev_val <= 0:
            prev_val = pd.to_numeric(old_close.get(dt), errors="coerce")
        ssi_val = pd.to_numeric(new_close_map.get(dt), errors="coerce")
        if pd.notna(prev_val) and prev_val > 0 and pd.notna(ssi_val) and ssi_val > 0:
            ratios.append(float(ssi_val) / float(prev_val))

    if not ratios:
        if (old['date'] < str(new['date'].min())).any():
            raise HistoryAlignmentError('History has no overlapping price observations')
        return daily_data_pipeline.merge_prices(old, new), False, 1.0

    scale_ratio = float(np.median(ratios))
    mismatch = abs(scale_ratio - 1.0) > tolerance
    dispersion = max(abs(r/scale_ratio - 1) for r in ratios)
    if dispersion > tolerance:
        raise HistoryAlignmentError('Overlapping history has inconsistent adjustment factors')
    if not mismatch:
        merged = daily_data_pipeline.merge_prices(old, new)
        return merged, False, 1.0

    if len(ratios) < 3:
        raise HistoryAlignmentError('Rebasing history requires at least three overlapping observations')

    earliest_ssi_date = str(new["date"].min())
    older = old.loc[old["date"] < earliest_ssi_date].copy()
    if not older.empty:
        for col in ("open", "high", "low", "close", "adjusted_open", "adjusted_high", "adjusted_low", "adjusted_close"):
            if col in older:
                vals = pd.to_numeric(older[col], errors="coerce")
                older[col] = (vals * scale_ratio).round(6)
        older["source"] = "DNSE_SSI_ADJUSTED"
        older["adjustment_status"] = "SOURCE_ADJUSTED"
        older["adjustment_source"] = "SSI_RESCALED"
        older["dnse_checksum"] = pd.NA
        older["row_checksum"] = pd.NA
        older = daily_data_pipeline.ensure_lineage(older, fetched_at)
    merged = daily_data_pipeline.merge_prices(older, new)
    return merged, True, scale_ratio


def _merge_actions(action_path: Path, incoming: pd.DataFrame) -> bool:
    existing = pd.read_csv(action_path, encoding="utf-8-sig") if action_path.exists() and action_path.stat().st_size > 0 else scraper.empty_frame(scraper.CA_COLUMNS)
    existing = scraper.ensure_columns(existing, scraper.CA_COLUMNS)
    before = daily_data_pipeline.action_fingerprint(existing)
    combined = pd.concat([existing, incoming], ignore_index=True)
    combined["ex_date"] = combined["ex_date"].astype("string").str.slice(0, 10)
    combined = combined.dropna(subset=["ticker", "ex_date", "action_type"]).drop_duplicates(
        ["ticker", "ex_date", "action_type", "cash_dividend", "stock_ratio", "rights_ratio"], keep="first"
    ).sort_values("ex_date").reset_index(drop=True)
    after = daily_data_pipeline.action_fingerprint(combined)
    if before != after:
        daily_data_pipeline.atomic_csv(action_path, scraper.ensure_columns(combined, scraper.CA_COLUMNS))
        return True
    return False


async def _fetch_recent_actions(md: Any, start_dt: datetime, end_dt: datetime) -> tuple[pd.DataFrame, set[str]]:
    frames: list[pd.DataFrame] = []
    changed_symbols: set[str] = set()
    cursor = start_dt
    while cursor <= end_dt:
        win_end = min(cursor + timedelta(days=5), end_dt)
        items = await md.get_corporate_actions_historical(cursor.strftime("%Y/%m/%d"), win_end.strftime("%Y/%m/%d"))
        for item in items:
            if str(getattr(item, "ratio", "") or "").strip() and getattr(item, "symbol", None):
                changed_symbols.add(str(item.symbol).strip().upper())
        df = ssi_actions_to_frame(items)
        if not df.empty:
            frames.append(df)
        cursor = win_end + timedelta(days=1)
    combined = pd.concat(frames, ignore_index=True) if frames else scraper.empty_frame(scraper.CA_COLUMNS)
    return combined, changed_symbols


async def refresh_universe_ssi(
    raw_dir: Path,
    symbols: list[str],
    *,
    concurrency: int = 4,
    rate_limit: int = 4,
    bootstrap_days: int = 1100,
) -> dict[str, Any]:
    """Fetch VNINDEX, corporate actions, and ticker OHLC bars asynchronously from SSI V3."""
    key = os.getenv("SSI_CONSUMER_ID", "").strip()
    secret = os.getenv("SSI_CONSUMER_SECRET", "").strip()
    if not key or not secret:
        raise RuntimeError("SSI_CONSUMER_ID and SSI_CONSUMER_SECRET are required")

    from ssi_sdk import AsyncAuth, AsyncData, Config

    now_vn = datetime.now(VN)
    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    to_date = now_vn.strftime("%Y/%m/%d")
    deep_from_date = (now_vn - timedelta(days=bootstrap_days)).strftime("%Y/%m/%d")

    vnindex_path = raw_dir / "vnindex_daily.csv"
    vnindex_existing = daily_data_pipeline.ensure_lineage(daily_data_pipeline.read_existing_prices(vnindex_path), fetched_at)
    latest_bm = str(vnindex_existing["date"].max())[:10] if not vnindex_existing.empty else None
    action_start = (datetime.fromisoformat(latest_bm) - timedelta(days=5)) if latest_bm else (now_vn.replace(tzinfo=None) - timedelta(days=60))
    action_end = now_vn.replace(tzinfo=None)

    cfg = Config(api_key=key, api_secret=secret, timeout_ms=25000, max_retries=2,
                 rate_limit_per_second=rate_limit, log_level="CRITICAL", auto_reconnect=False)

    updated: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    full_refetch_tickers: list[str] = []
    vnindex_info: dict[str, Any] = {}

    async with AsyncAuth(cfg) as auth:
        await auth.authenticate()
        async with AsyncData(auth) as data:
            md = data.market_data
            recent_actions, ca_changed_symbols = await _fetch_recent_actions(md, action_start, action_end)
            if not recent_actions.empty:
                for sym, group in recent_actions.groupby("ticker"):
                    sym_dir = raw_dir / str(sym)
                    if sym_dir.is_dir():
                        _merge_actions(sym_dir / "corporate_actions.csv", group)

            # Refresh VNINDEX with deep SSI history so trading calendar & benchmark align.
            bm_bars = await md.get_ohlc_1day_historical("VNINDEX", deep_from_date, to_date, size=1000)
            bm_ssi = ssi_bars_to_frame("VNINDEX", bm_bars, fetched_at, now_vn=now_vn, strict=False)
            if bm_ssi.empty:
                raise RuntimeError("SSI returned no VNINDEX OHLC bars")
            bm_merged, _, _ = merge_ssi_into_existing(vnindex_existing, bm_ssi, fetched_at)
            daily_data_pipeline.atomic_csv(vnindex_path, bm_merged)
            vnindex_info = {"rows": len(bm_merged), "latest_date": str(bm_merged["date"].max()), "source": "SSI"}

            sem = asyncio.Semaphore(max(1, concurrency))

            async def refresh_one(sym: str) -> None:
                sym_dir = raw_dir / sym
                sym_dir.mkdir(parents=True, exist_ok=True)
                price_path = sym_dir / "ta_daily.csv"
                existing = daily_data_pipeline.ensure_lineage(daily_data_pipeline.read_existing_prices(price_path), fetched_at)
                max_date = str(existing["date"].max())[:10] if not existing.empty else None
                use_deep = sym in CORE_DEEP_SYMBOLS or sym in ca_changed_symbols or not max_date
                from_date = deep_from_date if use_deep else (datetime.fromisoformat(max_date) - timedelta(days=7)).strftime("%Y/%m/%d")
                async with sem:
                    bars = await md.get_ohlc_1day_historical(sym, from_date, to_date, size=1000)
                ssi_df = ssi_bars_to_frame(sym, bars, fetched_at, now_vn=now_vn, strict=False)
                if ssi_df.empty:
                    if existing.empty:
                        raise RuntimeError("No SSI OHLC bars returned")
                    return
                try:
                    merged, needs_deep, _ = merge_ssi_into_existing(existing, ssi_df, fetched_at)
                except HistoryAlignmentError:
                    if use_deep:
                        raise
                    async with sem:
                        retry_bars = await md.get_ohlc_1day_historical(sym, deep_from_date, to_date, size=1000)
                    retry_df = ssi_bars_to_frame(sym, retry_bars, fetched_at, now_vn=now_vn, strict=False)
                    if retry_df.empty:
                        raise HistoryAlignmentError('Refetch returned no aligned history')
                    merged, needs_deep, _ = merge_ssi_into_existing(existing, retry_df, fetched_at)
                    use_deep = True
                    full_refetch_tickers.append(sym)
                if needs_deep and not use_deep:
                    async with sem:
                        deep_bars = await md.get_ohlc_1day_historical(sym, deep_from_date, to_date, size=1000)
                    deep_df = ssi_bars_to_frame(sym, deep_bars, fetched_at, now_vn=now_vn, strict=False)
                    if not deep_df.empty:
                        merged, _, _ = merge_ssi_into_existing(existing, deep_df, fetched_at)
                        full_refetch_tickers.append(sym)
                elif use_deep:
                    full_refetch_tickers.append(sym)

                daily_data_pipeline.atomic_csv(price_path, merged)
                daily_data_pipeline.update_diagnostics(
                    sym_dir, merged, [scraper.diagnostic("TA_DAILY", "SSI", "OK", rows=len(ssi_df))]
                )
                updated.append({"ticker": sym, "rows": len(merged), "latest_date": str(merged["date"].max())})

            async def safe_one(sym: str) -> None:
                try:
                    await refresh_one(sym)
                except Exception as exc:
                    LOG.warning("[%s] SSI refresh failed: %s", sym, exc)
                    failed.append({"ticker": sym, "error": f"{type(exc).__name__}: {exc}"})

            await asyncio.gather(*(safe_one(sym) for sym in symbols))

    return {
        "requested_tickers": len(symbols),
        "updated_tickers": len(updated),
        "failed_tickers": failed,
        "full_refetch_tickers": len(set(full_refetch_tickers)),
        "ca_changed_symbols": sorted(ca_changed_symbols),
        "benchmark": vnindex_info,
        "latest_market_date": max((item["latest_date"] for item in updated), default=vnindex_info.get("latest_date")),
    }


def write_market_context(analysis_dir: Path) -> dict[str, Any]:
    """Generate analysis_data/market_context.json from benchmark_daily & signals_latest."""
    db_path = analysis_dir / "stocks_analysis.sqlite"
    sig_path = analysis_dir / "signals.sqlite"
    with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        bm = [dict(r) for r in db.execute(
            "SELECT date, close, adjusted_close, volume, return_1d FROM benchmark_daily "
            "WHERE analysis_ready=1 AND adjusted_close IS NOT NULL ORDER BY date DESC LIMIT 200"
        )]
    bm.reverse()
    closes = [float(r["adjusted_close"]) for r in bm]
    latest = bm[-1] if bm else {}
    ma50 = sum(closes[-50:]) / 50 if len(closes) >= 50 else None
    ma100 = sum(closes[-100:]) / 100 if len(closes) >= 100 else None
    ma200 = sum(closes[-200:]) / 200 if len(closes) >= 200 else None
    regime = "BULL_ABOVE_REGIME_MA" if (closes and ma50 and closes[-1] >= ma50) else "DEFENSIVE_BELOW_REGIME_MA"
    counts: dict[str, int] = {}
    if sig_path.exists():
        with closing(sqlite3.connect(f"file:{sig_path.as_posix()}?mode=ro", uri=True)) as db:
            for action, cnt in db.execute("SELECT final_action, COUNT(*) FROM signals_latest GROUP BY final_action"):
                counts[str(action)] = int(cnt)
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source": "SSI",
        "latest_date": str(latest.get("date") or "")[:10],
        "close": latest.get("adjusted_close"),
        "return_1d": latest.get("return_1d"),
        "volume": latest.get("volume"),
        "ma50": round(ma50, 2) if ma50 is not None else None,
        "ma100": round(ma100, 2) if ma100 is not None else None,
        "ma200": round(ma200, 2) if ma200 is not None else None,
        "regime": regime,
        "actions": counts,
    }
    daily_data_pipeline.atomic_json(analysis_dir / "market_context.json", payload)
    return payload


def rebuild_analysis(raw_dir: Path, analysis_dir: Path, *, skip_backtest: bool = False) -> dict[str, Any]:
    """Rebuild SQLite analysis DB, signals, backtest report, market context and pipeline state."""
    started = datetime.now(timezone.utc)
    register_ssi_sources()
    analysis_dir.mkdir(parents=True, exist_ok=True)
    analysis_manifest = prepare_analysis_data.build(raw_dir, analysis_dir)
    strategy_manifest = strategy_engine.build(
        analysis_dir / "stocks_analysis.sqlite",
        analysis_dir,
        ROOT / "strategy_config.json",
    )
    backtest_summary = None
    if not skip_backtest:
        report = backtest_engine.run(
            analysis_dir / "stocks_analysis.sqlite",
            analysis_dir,
            compare_components=False,
        )
        backtest_summary = {
            "generated_at_utc": report.get("generated_at_utc"),
            "data_latest_date": report.get("data_latest_date"),
            "simulation_version": report.get("simulation_version"),
        }
    context = write_market_context(analysis_dir)
    finished = datetime.now(timezone.utc)
    state = {
        "status": "success",
        "primary_source": "SSI",
        "started_at_utc": started.isoformat(),
        "finished_at_utc": finished.isoformat(),
        "duration_seconds": round((finished - started).total_seconds(), 2),
        "requested_tickers": analysis_manifest.get("completed_tickers", 0),
        "updated_tickers": analysis_manifest.get("completed_tickers", 0),
        "failed_tickers": [],
        "latest_market_date": context.get("latest_date"),
        "analysis_manifest": analysis_manifest,
        "strategy_manifest": strategy_manifest,
        "backtest": backtest_summary,
    }
    daily_data_pipeline.atomic_json(analysis_dir / "pipeline_state.json", scraper.json_safe(state))
    return state


def resolve_ready_symbols(raw_dir: Path, explicit: str | None) -> list[str]:
    if explicit:
        return sorted({s.strip().upper() for s in explicit.split(",") if s.strip()})
    summary_path = raw_dir / "summary_metadata.csv"
    allowed: set[str] | None = None
    if summary_path.exists():
        summary = prepare_analysis_data.read_csv_if_present(summary_path)
        if "ticker" in summary.columns:
            allowed = set(prepare_analysis_data.normalize_ticker(summary["ticker"]).dropna())
    return sorted(
        p.name.upper() for p in raw_dir.iterdir()
        if p.is_dir() and (p / "diagnostics.json").exists() and (allowed is None or p.name.upper() in allowed)
    )


def run_pipeline(
    raw_dir: Path,
    analysis_dir: Path,
    *,
    seed_dir: Path | None = DEFAULT_SEED_RAW,
    symbols_csv: str | None = None,
    skip_fetch: bool = False,
    skip_backtest: bool = False,
    concurrency: int = 4,
    rate_limit: int = 4,
) -> dict[str, Any]:
    raw_dir = raw_dir.resolve()
    analysis_dir = analysis_dir.resolve()
    seeded = seed_raw_dir(raw_dir, seed_dir)
    symbols = resolve_ready_symbols(raw_dir, symbols_csv)
    if not symbols:
        raise RuntimeError(f"No ticker directories ready in {raw_dir}")

    started = datetime.now(timezone.utc)
    fetch_summary: dict[str, Any] = {"skipped": True}
    if not skip_fetch:
        fetch_summary = asyncio.run(
            refresh_universe_ssi(raw_dir, symbols, concurrency=concurrency, rate_limit=rate_limit)
        )
        failures = fetch_summary.get("failed_tickers", [])
        if len(failures) / len(symbols) > 0.20:
            raise RuntimeError(f"SSI refresh failure ratio exceeded 20%: {len(failures)}/{len(symbols)}")

    state = rebuild_analysis(raw_dir, analysis_dir, skip_backtest=skip_backtest)
    failures = fetch_summary.get("failed_tickers", []) if isinstance(fetch_summary, dict) else []
    state["started_at_utc"] = started.isoformat()
    state["duration_seconds"] = round((datetime.now(timezone.utc) - started).total_seconds(), 2)
    state["seeded_files"] = seeded
    state["failed_tickers"] = failures
    state["status"] = "degraded" if failures else "success"
    state["ssi_fetch"] = {k: v for k, v in fetch_summary.items() if k != "failed_tickers"}
    daily_data_pipeline.atomic_json(analysis_dir / "pipeline_state.json", scraper.json_safe(state))
    return state


def main() -> None:
    parser = argparse.ArgumentParser(description="SSI V3 data refresh and X10 SQLite/signals/backtest builder")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "scraper_output")
    parser.add_argument("--analysis-dir", type=Path, default=ROOT / "analysis_data")
    parser.add_argument("--seed-raw-dir", type=Path, default=DEFAULT_SEED_RAW)
    parser.add_argument("--no-seed", action="store_true")
    parser.add_argument("--symbols", help="Comma-separated symbol subset")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--rate-limit", type=int, default=4)
    parser.add_argument("--skip-fetch", action="store_true")
    parser.add_argument("--skip-backtest", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    state = run_pipeline(
        args.raw_dir,
        args.analysis_dir,
        seed_dir=None if args.no_seed else args.seed_raw_dir,
        symbols_csv=args.symbols,
        skip_fetch=args.skip_fetch,
        skip_backtest=args.skip_backtest,
        concurrency=args.concurrency,
        rate_limit=args.rate_limit,
    )
    print(json.dumps({k: v for k, v in state.items() if k != "failed_tickers"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Automated daily EOD pipeline orchestrator and SQLite maintenance for X10."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import gc
import json
import logging
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOG = logging.getLogger("x10.daily_eod_job")
VN = timezone(timedelta(hours=7))


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def _job_lock(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        import fcntl
        with lock_path.open("a+", encoding="utf-8") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError(f"Another daily_eod_job instance holds lock: {lock_path}") from exc
            try:
                yield
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    else:
        fd = None
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
            os.write(fd, str(os.getpid()).encode("ascii"))
            yield
        except FileExistsError as exc:
            raise RuntimeError(f"Another daily_eod_job instance holds lock: {lock_path}") from exc
        finally:
            if fd is not None:
                os.close(fd)
                try:
                    lock_path.unlink(missing_ok=True)
                except OSError:
                    pass


def prune_web_platform_db(
    db_path: Path,
    *,
    keep_days: int = 7,
    audit_keep_days: int = 30,
    vacuum: bool = True,
) -> dict[str, Any]:
    """Prune high-volume realtime tick logs and expired sessions while preserving user data."""
    if not db_path.exists():
        return {"status": "SKIPPED", "reason": "web_platform.sqlite missing", "path": str(db_path)}

    size_before = db_path.stat().st_size
    now_vn = datetime.now(VN)
    cutoff_rt = (now_vn - timedelta(days=max(1, keep_days))).isoformat(timespec="seconds")
    cutoff_audit = (now_vn - timedelta(days=max(1, audit_keep_days))).isoformat(timespec="seconds")
    now_epoch = time.time()

    deleted: dict[str, int] = {}
    with closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        plans: list[tuple[str, str, tuple[Any, ...]]] = [
            ("market_events", "DELETE FROM market_events WHERE as_of < ?", (cutoff_rt,)),
            ("ssi_intraday", "DELETE FROM ssi_intraday WHERE time < ?", (cutoff_rt,)),
            ("web_sessions", "DELETE FROM web_sessions WHERE expires < ?", (now_epoch,)),
            ("pretrade_tickets", "DELETE FROM pretrade_tickets WHERE expires < ?", (now_epoch,)),
            ("api_audit_logs", "DELETE FROM api_audit_logs WHERE created_at < ?", (cutoff_audit,)),
        ]
        for table, sql, params in plans:
            if table in tables:
                cur = conn.execute(sql, params)
                deleted[table] = max(0, cur.rowcount)
        conn.commit()
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        if vacuum:
            conn.execute("VACUUM")

    size_after = db_path.stat().st_size
    return {
        "status": "OK",
        "path": str(db_path),
        "keep_days": keep_days,
        "deleted_rows": deleted,
        "size_mb_before": round(size_before / 1048576, 2),
        "size_mb_after": round(size_after / 1048576, 2),
        "saved_mb": round((size_before - size_after) / 1048576, 2),
    }


def rebuild_backtest_artifacts(data_dir: Path) -> dict[str, Any]:
    """Rebuild artifacts whose market-date must match the newly published EOD database."""
    import backtest_engine

    started = time.monotonic()
    report = backtest_engine.run(
        data_dir / "stocks_analysis.sqlite",
        data_dir,
        compare_components=False,
    )
    return {
        "status": "OK",
        "data_latest_date": report.get("data_latest_date"),
        "generated_at_utc": report.get("generated_at_utc"),
        "simulation_version": report.get("simulation_version"),
        "duration_seconds": round(time.monotonic() - started, 2),
    }


def publish_pipeline_state(data_dir: Path, report: dict[str, Any]) -> dict[str, Any]:
    """Publish a compact, current health state after the complete daily job succeeds."""
    build = report.get("steps", {}).get("build", {})
    backtest = report.get("steps", {}).get("backtest", {})
    signals = build.get("signals", {}) if isinstance(build, dict) else {}
    started = datetime.fromisoformat(str(report["started_at"]))
    finished = datetime.fromisoformat(str(report["finished_at"]))
    state = {
        "schema_version": "daily-eod-1",
        "status": "success",
        "primary_source": "SSI",
        "active_ingestion_source": "SSI",
        "started_at_utc": started.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "finished_at_utc": finished.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "duration_seconds": round((finished - started).total_seconds(), 2),
        "requested_tickers": build.get("price_tickers"),
        "updated_tickers": build.get("price_tickers"),
        "latest_market_date": str(build.get("price_max_date") or "")[:10] or None,
        "strategy_manifest": {
            "signal_date": signals.get("signal_date"),
            "tickers": signals.get("tickers"),
            "original_business_functions": signals.get("original_business_functions"),
        },
        "backtest": {
            "generated_at_utc": backtest.get("generated_at_utc"),
            "data_latest_date": backtest.get("data_latest_date"),
            "simulation_version": backtest.get("simulation_version"),
        },
        # Historical rows retain their audited lineage; new network ingestion is SSI.
        "historical_lineage_sources": sorted((build.get("price_sources") or {}).keys()),
        "orchestrator": "deploy/daily_eod_job.py",
    }
    _atomic_json(data_dir / "pipeline_state.json", state)
    return state


def publish_last_successful_state(data_dir: Path) -> dict[str, Any]:
    receipt_path = data_dir / "last_daily_eod_run.json"
    report = json.loads(receipt_path.read_text(encoding="utf-8"))
    if report.get("status") != "OK":
        raise RuntimeError(f"Cannot publish state from unsuccessful receipt: {receipt_path}")
    return publish_pipeline_state(data_dir, report)


def run_job(
    *,
    data_dir: Path,
    workers: int = 8,
    skip_fetch: bool = False,
    prune_only: bool = False,
    prune_realtime_days: int = 7,
    vacuum_web_db: bool = False,
    restart_service: str = "",
) -> dict[str, Any]:
    """Execute incremental EOD backfill, staged SQLite rebuild, validation, and DB pruning."""
    started = datetime.now(VN).isoformat(timespec="seconds")
    report: dict[str, Any] = {
        "started_at": started,
        "data_dir": str(data_dir),
        "status": "FAILED",
        "steps": {},
    }

    with _job_lock(data_dir / ".daily_eod.lock"):
        if not prune_only:
            from x10web import market_backfill

            if not skip_fetch:
                LOG.info("Step 1/4: Incremental EOD fetch via market_backfill (workers=%d)...", workers)
                fetch_res = market_backfill.run_fetch(data_dir, workers=workers, refresh_cache=True)
                report["steps"]["fetch"] = fetch_res

            LOG.info("Step 2/5: Building staged SQLite + recomputing signals.sqlite...")
            build_stats = market_backfill.run_build(data_dir)
            report["steps"]["build"] = build_stats

            # The build can retain several GB of temporary pandas/numpy objects until
            # collection. Release them before the memory-heavy historical simulation.
            del build_stats
            gc.collect()
            LOG.info("Step 3/5: Rebuilding backtest artifacts for the new EOD date...")
            report["steps"]["backtest"] = rebuild_backtest_artifacts(data_dir)
            gc.collect()

            LOG.info("Step 4/5: Validating published analysis_data integrity...")
            val_proc = subprocess.run(
                [sys.executable, str(ROOT / "validate_analysis_data.py"), "--analysis-dir", str(data_dir)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            report["steps"]["validate"] = {
                "returncode": val_proc.returncode,
                "stdout": (val_proc.stdout or "")[-2000:],
                "stderr": (val_proc.stderr or "")[-2000:],
            }
            if val_proc.returncode != 0:
                report["finished_at"] = datetime.now(VN).isoformat(timespec="seconds")
                _atomic_json(data_dir / "last_daily_eod_run.json", report)
                raise RuntimeError(f"validate_analysis_data.py failed (exit={val_proc.returncode})")

        if prune_realtime_days > 0 or vacuum_web_db:
            LOG.info("Step 5/5: Maintaining web_platform.sqlite (keep_days=%d, vacuum=%s)...", prune_realtime_days, vacuum_web_db)
            prune_res = prune_web_platform_db(
                data_dir / "web_platform.sqlite",
                keep_days=prune_realtime_days,
                vacuum=vacuum_web_db,
            )
            report["steps"]["prune_web_db"] = prune_res

        if restart_service and os.name != "nt":
            LOG.info("Restarting systemd service: %s", restart_service)
            svc_proc = subprocess.run(["systemctl", "restart", restart_service], capture_output=True, text=True)
            report["steps"]["restart_service"] = {
                "service": restart_service,
                "returncode": svc_proc.returncode,
                "stderr": (svc_proc.stderr or "").strip(),
            }
            if svc_proc.returncode != 0:
                report["finished_at"] = datetime.now(VN).isoformat(timespec="seconds")
                _atomic_json(data_dir / "last_daily_eod_run.json", report)
                raise RuntimeError(f"systemctl restart {restart_service} failed: {svc_proc.stderr}")

        report["status"] = "OK"
        report["finished_at"] = datetime.now(VN).isoformat(timespec="seconds")
        if not prune_only:
            report["steps"]["publish_pipeline_state"] = publish_pipeline_state(data_dir, report)
            from x10web.lineage import write_manifest
            report["steps"]["lineage_manifest"] = write_manifest(data_dir, pipeline_report=report)
        _atomic_json(data_dir / "last_daily_eod_run.json", report)
    return report


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="X10 automated daily EOD update and SQLite maintenance")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "analysis_data")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--skip-fetch", action="store_true")
    parser.add_argument("--prune-only", action="store_true", help="Only prune web_platform.sqlite (skip market fetch/build)")
    parser.add_argument("--prune-realtime-days", type=int, default=7)
    parser.add_argument("--vacuum-web-db", action="store_true")
    parser.add_argument("--restart-service", default="", help="Systemd service name to restart after validation (Linux only)")
    parser.add_argument("--publish-last-state", action="store_true",
                        help="Re-publish pipeline_state.json from the latest successful daily receipt")
    args = parser.parse_args(argv)

    if args.publish_last_state:
        print(json.dumps(publish_last_successful_state(args.data_dir.resolve()), ensure_ascii=False, default=str))
        return 0

    result = run_job(
        data_dir=args.data_dir.resolve(),
        workers=args.workers,
        skip_fetch=args.skip_fetch,
        prune_only=args.prune_only,
        prune_realtime_days=args.prune_realtime_days,
        vacuum_web_db=args.vacuum_web_db,
        restart_service=args.restart_service.strip(),
    )
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

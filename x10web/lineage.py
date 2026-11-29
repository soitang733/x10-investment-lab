"""Safe, auditable lineage metadata for X10 analysis artifacts."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any


ARTIFACTS = (
    "stocks_analysis.sqlite",
    "signals.sqlite",
    "backtest_report.json",
    "backtest_equity.csv",
    "backtest_trades.csv",
    "pipeline_state.json",
)

TABLES = {
    "stocks_analysis.sqlite": (
        "companies",
        "price_daily",
        "benchmark_daily",
        "data_quality",
        "sync_runs",
        "dataset_manifest",
    ),
    "signals.sqlite": ("signals_latest", "model_events", "model_positions", "model_runs"),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_counts(path: Path, tables: tuple[str, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
            existing = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in tables:
                if table in existing:
                    counts[table] = int(db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    except sqlite3.Error:
        return {}
    return counts


def _read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def build_manifest(data_dir: Path, *, pipeline_report: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a credential-free manifest with hashes and row counts.

    Only artifact names relative to ``data_dir`` are emitted. This deliberately
    excludes absolute paths, environment values, user data and credentials.
    """
    data_dir = Path(data_dir).resolve()
    pipeline_state = _read_object(data_dir / "pipeline_state.json")
    report = pipeline_report or _read_object(data_dir / "last_daily_eod_run.json")
    files: list[dict[str, Any]] = []
    row_counts: dict[str, dict[str, int]] = {}
    for name in ARTIFACTS:
        path = data_dir / name
        if not path.is_file():
            continue
        stat = path.stat()
        digest = _sha256(path)
        verified_stat = path.stat()
        if (stat.st_size, stat.st_mtime_ns) != (verified_stat.st_size, verified_stat.st_mtime_ns):
            raise RuntimeError(f"Artifact changed while hashing: {name}")
        files.append({
            "path": name,
            "bytes": verified_stat.st_size,
            "sha256": digest,
            "mtime_ns": verified_stat.st_mtime_ns,
            "modified_at_utc": datetime.fromtimestamp(verified_stat.st_mtime, timezone.utc).isoformat(timespec="seconds"),
        })
        if name in TABLES:
            row_counts[name] = _sqlite_counts(path, TABLES[name])

    validation = (report.get("steps") or {}).get("validate") or {}
    validation_passed = validation.get("returncode") == 0
    status = "OK" if files and validation_passed else "REVIEW"
    return {
        "schema_version": "x10-lineage-1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": status,
        "primary_source": pipeline_state.get("primary_source") or "SSI",
        "latest_market_date": pipeline_state.get("latest_market_date"),
        "pipeline": {
            "schema_version": pipeline_state.get("schema_version"),
            "started_at_utc": pipeline_state.get("started_at_utc"),
            "finished_at_utc": pipeline_state.get("finished_at_utc"),
            "orchestrator": pipeline_state.get("orchestrator"),
        },
        "validation": {
            "status": "PASS" if validation.get("returncode") == 0 else ("NOT_RECORDED" if not validation else "FAIL"),
            "returncode": validation.get("returncode"),
        },
        "artifacts": files,
        "row_counts": row_counts,
    }


def write_manifest(data_dir: Path, *, pipeline_report: dict[str, Any] | None = None) -> dict[str, Any]:
    data_dir = Path(data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    payload = build_manifest(data_dir, pipeline_report=pipeline_report)
    target = data_dir / "run_manifest.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, target)
    return payload


def quality_payload(data_dir: Path, diagnostics: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a concise web-safe quality view, regenerating lineage if absent."""
    data_dir = Path(data_dir).resolve()
    manifest_path = data_dir / "run_manifest.json"
    manifest = _read_object(manifest_path)
    if not manifest:
        manifest = build_manifest(data_dir)
    diagnostics = diagnostics or {}
    artifacts = [
        item for item in (manifest.get("artifacts") or [])
        if isinstance(item, dict) and str(item.get("path") or "") in ARTIFACTS
    ]
    changed: list[str] = []
    for item in artifacts:
        name = str(item.get("path") or "")
        current = data_dir / name
        try:
            stat = current.stat()
            if stat.st_size != int(item.get("bytes", -1)) or stat.st_mtime_ns != int(item.get("mtime_ns", -1)):
                changed.append(name)
        except (OSError, TypeError, ValueError):
            changed.append(name or "UNKNOWN")
    snapshot_matches = bool(artifacts) and not changed
    status = manifest.get("status", "REVIEW")
    if not snapshot_matches:
        status = "REVIEW"
    return {
        "status": status,
        "source": manifest.get("primary_source", "SSI"),
        "latest_market_date": manifest.get("latest_market_date"),
        "generated_at_utc": manifest.get("generated_at_utc"),
        "validation": manifest.get("validation") or {},
        "artifact_integrity": {
            "count": len(artifacts),
            "hashes_recorded": bool(artifacts) and all(bool(item.get("sha256")) for item in artifacts),
            "snapshot_matches": snapshot_matches,
            "changed_or_missing": changed,
            "items": artifacts,
        },
        "row_counts": manifest.get("row_counts") or {},
        "data_quality": diagnostics.get("data_quality") or [],
        "recent_sync_runs": (diagnostics.get("sync_runs") or [])[:5],
    }

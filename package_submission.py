"""Package allowed submission sources and report the scope of credential checks."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parent
DEFAULT_OUT = ROOT / "submission_dist" / "X10_FinTech_Submission.zip"
ALLOWED_DIRS = {
    'web', 'x10web', 'docs', 'data_sample', 'report', 'deploy', 'api',
    'supabase', 'supabase_bundle', 'tests', '.github',
}
ALLOWED_ROOT_FILES = set('''
.env.example .gitignore .vercelignore vercel.json README.md README_LOCAL.md RUN_X10_LOCAL.md BAN-GIAO-WEB.md DEPLOY_AZURE_VERCEL.md
package.json dashboard.html webapp.html WEBAPP_LOCAL.md
BOT_DATA_OPERATIONS.md BOT_GEMINI_FLOW.md CLOUD_DEPLOYMENT.md DATA_SYNC_POLICY.md
OPTIMIZATION_RESEARCH.md REFERENCE_REVIEW.md
requirements.txt requirements-web.txt requirements-ssi.txt requirements-test.txt strategy_config.json
app_security.py backtest_engine.py daily_data_pipeline.py dnse_financial_snapshot.py
dnse_session_candle.py market_quotes.py model_portfolio.py paper_trading.py
prepare_analysis_data.py stock_ai_reply.py stock_data_api.py stock_local_store.py
stock_report.py stock_research.py strategy_engine.py unified_strategy.py
vn_stock_scraper_complete.py web_platform.py validate_analysis_data.py
bootstrap_remaining.py build_supabase_bundle.py materialize_raw_baseline.py
migrate_data_lineage.py optimize_unified_strategy.py portfolio_experiments.py
recover_pipeline_state.py robust_optimizer.py strategy_ablation.py telegram_bot.py
validate_news_ai.py
production_smoke.py
run_all_tests.py
package_submission.py reproduce.py reproduce.ps1 repro_expected.json chart_tools.js configure-ai.ps1 configure-ssi.ps1
start-x10.ps1 stop-x10.ps1 run-ssi-pipeline.ps1 install_ssi_daily_task.ps1
deploy_check.ps1 install_api_task.ps1 install_bootstrap_task.ps1
install_daily_task.ps1 install_telegram_task.ps1 prepare_cloud_deploy.ps1
probe-ssi.ps1 refresh_analysis_data.ps1 run_bootstrap.ps1
run_daily_pipeline.ps1 run_stock_api.ps1 run_telegram_bot.ps1
START-DEMO.cmd MO-X10.cmd brand-x10.png app-icon.svg manifest.webmanifest
'''.split())

EXCLUDED_DIRS = {
    ".git", ".local-run", ".runtime", ".venv", ".pytest_cache", ".mypy_cache",
    ".vercel", ".supabase", "__pycache__", "node_modules", "analysis_data",
    "demo_data", "scraper_output", "submission_dist", "tmp", "outputs", "shots",
}
EXCLUDED_PREFIXES = ("handoff/checks/", "handoff/claude-author/", "handoff/claude-review/", "handoff/design-audit/", "handoff/product-research-", "exports/")
EXCLUDED_FILES = {".env", ".env.local", "web_platform.sqlite", "stocks_analysis.sqlite", "signals.sqlite"}
FORBIDDEN_SUFFIXES = (".sqlite", ".sqlite-wal", ".sqlite-shm", ".parquet", ".db", ".pem", ".key", ".pfx", ".p12", ".tar", ".gz", ".tgz", ".zip")
FORBIDDEN_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"tvly-[0-9A-Za-z_-]{16,}"),
    re.compile(r"GOCSPX-[0-9A-Za-z_-]{16,}"),
    re.compile(r"sk-[0-9A-Za-z]{24,}"),
    re.compile(r'<RSAKeyValue>\s*<Modulus>[A-Za-z0-9+/=]{30,}'),
    re.compile(r'PFJTQUtleVZhbHVl[A-Za-z0-9+/=]{50,}'),
    re.compile(r'''(?i)["']?(?:SSI_CONSUMER_ID|SSI_CONSUMER_SECRET|consumerSecret|consumerId|api[_ -]?key|api[_ -]?secret)["']?\s*[:=]\s*["']?[A-Za-z0-9]{24,64}["']?(?=$|[\s,;}])'''),
)


def is_excluded(rel_posix: str) -> bool:
    parts = rel_posix.split("/")
    if (
        rel_posix.startswith("supabase/")
        and not rel_posix.startswith("supabase/migrations/")
        and rel_posix != "supabase/config.jsonc"
    ):
        return True
    if rel_posix.startswith("supabase_bundle/data/") or rel_posix == "supabase_bundle/manifest.json":
        return True
    if len(parts) == 1:
        if parts[0] not in ALLOWED_ROOT_FILES and not re.fullmatch(r'test_[a-z0-9_]+\.(py|js)', parts[0]):
            return True
    elif parts[0] not in ALLOWED_DIRS:
        return True
    if any(p in EXCLUDED_DIRS for p in parts[:-1]) or parts[0] in EXCLUDED_DIRS:
        return True
    if rel_posix.startswith(EXCLUDED_PREFIXES):
        return True
    name = parts[-1]
    if name in EXCLUDED_FILES or name.startswith(".env.") and name != ".env.example":
        return True
    if name.endswith(FORBIDDEN_SUFFIXES) or name.endswith(".log"):
        return True
    return False


def collect_files() -> list[Path]:
    files = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT.resolve()):
            continue
        rel = path.relative_to(ROOT).as_posix()
        if is_excluded(rel):
            continue
        files.append(path)
    return files


def scan_for_secrets(files: list[Path]) -> list[str]:
    findings = []
    for path in files:
        if path.suffix.lower() not in {".py", ".js", ".mjs", ".cjs", ".ps1", ".cmd", ".json", ".jsonc", ".md", ".html", ".css", ".txt", ".example", ".csv", ".yaml", ".yml", ".toml"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pat in FORBIDDEN_PATTERNS:
            if pat.search(text):
                label = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)
                findings.append(f"{label}: matched {pat.pattern}")
    return findings


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and verify clean X10 submission ZIP")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()

    files = collect_files()
    secrets_found = scan_for_secrets(files)
    if secrets_found:
        raise SystemExit(f"REFUSING SUBMISSION: potential secrets detected: {secrets_found}")

    manifest = []
    if not args.verify_only:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(args.out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in files:
                rel = path.relative_to(ROOT).as_posix()
                zf.write(path, rel)
                manifest.append({"path": rel, "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        manifest_path = args.out.with_suffix(".manifest.json")
        manifest_path.write_text(json.dumps({"files_count": len(manifest), "files": manifest}, indent=2, ensure_ascii=False), encoding="utf-8")

    summary = {
        "credential_scan_passed": True,
        "scan_scope": "Allowlisted sources; known AI key, SSI credential assignment and RSA patterns. Not a guarantee that all possible secrets are detected.",
        "secret_hits": 0,
        "file_count": len(files),
        "output_zip": None if args.verify_only else str(args.out),
        "has_env_example": any(p.name == ".env.example" for p in files),
        "has_readme": any(p.name == "README.md" for p in files),
        "has_data_sample": any(p.relative_to(ROOT).as_posix().startswith("data_sample/") for p in files),
        "has_report": any(p.relative_to(ROOT).as_posix().startswith("report/") for p in files),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

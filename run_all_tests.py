"""Run every root test module in an isolated Python process.

Isolation prevents module-level caches, background executors and patched global
state from one integration suite leaking into another suite.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent


def modules() -> list[str]:
    return [path.stem for path in sorted(ROOT.glob("test_*.py")) if path.is_file()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chạy toàn bộ test X10 theo module cô lập")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    found = modules()
    if not found:
        print("Không tìm thấy test_*.py", file=sys.stderr)
        return 2
    verbosity = [] if args.quiet else ["-v"]
    child_env = os.environ.copy()
    local_ssi = ROOT / ".runtime" / "ssi-v3-python"
    if local_ssi.is_dir():
        existing = child_env.get("PYTHONPATH", "")
        child_env["PYTHONPATH"] = str(local_ssi) + (os.pathsep + existing if existing else "")
    github_actions = os.environ.get("GITHUB_ACTIONS", "").lower() == "true"
    for index, module in enumerate(found, 1):
        print(f"\n=== [{index}/{len(found)}] {module} ===", flush=True)
        process = subprocess.Popen(
            [sys.executable, "-m", "unittest", module, *verbosity],
            cwd=ROOT,
            env=child_env,
        )
        try:
            returncode = process.wait()
        except KeyboardInterrupt:
            # On GitHub's Windows host a console interrupt can race with child
            # process teardown.  Accept only a child that has already exited;
            # never hide a real cancellation or a running interrupted test.
            returncode = process.poll()
            if not github_actions or returncode is None:
                raise
            print(f"CI_CONSOLE_TEARDOWN_RACE: {module}", file=sys.stderr, flush=True)
        if returncode != 0:
            print(f"TEST_MODULE_FAILED: {module}", file=sys.stderr)
            return returncode
    print(f"X10_ALL_TEST_MODULES_PASS modules={len(found)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

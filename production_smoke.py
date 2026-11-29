"""Non-destructive smoke checks for a deployed X10 instance."""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


DEFAULT_CHECKS = (
    ("/", "html"),
    ("/health", "json"),
    ("/v1/web/status", "json"),
    ("/v1/web/data-quality", "json"),
    ("/v1/open/health", "json"),
)


def check_deployment(base_url: str, *, timeout: float = 12.0) -> dict[str, Any]:
    base = base_url.rstrip("/") + "/"
    results: list[dict[str, Any]] = []
    for path, expected in DEFAULT_CHECKS:
        url = urljoin(base, path.lstrip("/"))
        item: dict[str, Any] = {"path": path, "status": "FAIL", "http_status": None}
        try:
            req = Request(url, headers={"User-Agent": "X10-Production-Smoke/1.0", "Accept": "application/json,text/html"})
            with urlopen(req, timeout=timeout) as response:
                body = response.read(2_000_000)
                content_type = response.headers.get("Content-Type", "").lower()
                item["http_status"] = response.status
                if response.status != 200:
                    item["reason"] = f"HTTP {response.status}"
                elif expected == "json":
                    payload = json.loads(body.decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise ValueError("JSON root is not an object")
                    item["status"] = "PASS"
                    item["content_type"] = content_type
                elif b"<html" not in body.lower() and b"<!doctype html" not in body.lower():
                    item["reason"] = "Response is not an HTML document"
                else:
                    item["status"] = "PASS"
                    item["content_type"] = content_type
        except (HTTPError, URLError, TimeoutError, ValueError, UnicodeError, OSError) as exc:
            item["reason"] = str(exc)[:300]
            if isinstance(exc, HTTPError):
                item["http_status"] = exc.code
        results.append(item)
    passed = sum(item["status"] == "PASS" for item in results)
    return {
        "status": "PASS" if passed == len(results) else "FAIL",
        "base_url": base.rstrip("/"),
        "passed": passed,
        "total": len(results),
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kiểm tra nhanh bản X10 đã triển khai")
    parser.add_argument("--base-url", default=os.getenv("X10_PRODUCTION_URL", ""))
    parser.add_argument("--timeout", type=float, default=12.0)
    args = parser.parse_args(argv)
    if not args.base_url.strip():
        parser.error("Cần --base-url hoặc biến X10_PRODUCTION_URL")
    result = check_deployment(args.base_url.strip(), timeout=max(1.0, args.timeout))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

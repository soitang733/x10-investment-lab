from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from x10web.lineage import build_manifest, quality_payload, write_manifest


class DataLineageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        with closing(sqlite3.connect(self.root / "stocks_analysis.sqlite")) as db:
            with db:
                db.execute("CREATE TABLE companies(ticker TEXT)")
                db.executemany("INSERT INTO companies VALUES(?)", [("FPT",), ("SSI",)])
                db.execute("CREATE TABLE data_quality(metric TEXT, value REAL)")
                db.execute("INSERT INTO data_quality VALUES('coverage', 1.0)")
        (self.root / "pipeline_state.json").write_text(json.dumps({
            "schema_version": "daily-eod-1",
            "primary_source": "SSI",
            "latest_market_date": "2026-11-28",
            "orchestrator": "deploy/daily_eod_job.py",
        }), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_manifest_hashes_files_counts_rows_and_leaks_no_absolute_path(self):
        manifest = build_manifest(self.root)
        self.assertEqual(manifest["primary_source"], "SSI")
        self.assertEqual(manifest["row_counts"]["stocks_analysis.sqlite"]["companies"], 2)
        self.assertTrue(all(len(item["sha256"]) == 64 for item in manifest["artifacts"]))
        self.assertNotIn(str(self.root), json.dumps(manifest))

    def test_write_and_quality_payload(self):
        report = {"steps": {"validate": {"returncode": 0}}}
        written = write_manifest(self.root, pipeline_report=report)
        self.assertTrue((self.root / "run_manifest.json").exists())
        payload = quality_payload(self.root, {"data_quality": [{"metric": "coverage"}]})
        self.assertEqual(payload["artifact_integrity"]["count"], len(written["artifacts"]))
        self.assertTrue(payload["artifact_integrity"]["hashes_recorded"])
        self.assertTrue(payload["artifact_integrity"]["snapshot_matches"])
        self.assertEqual(payload["status"], "OK")
        self.assertEqual(payload["data_quality"][0]["metric"], "coverage")

        (self.root / "pipeline_state.json").write_text('{"primary_source":"SSI","changed":true}', encoding="utf-8")
        changed = quality_payload(self.root)
        self.assertEqual(changed["status"], "REVIEW")
        self.assertFalse(changed["artifact_integrity"]["snapshot_matches"])
        self.assertIn("pipeline_state.json", changed["artifact_integrity"]["changed_or_missing"])

    def test_missing_validation_never_reports_ok(self):
        manifest = build_manifest(self.root, pipeline_report={})
        self.assertEqual(manifest["status"], "REVIEW")
        self.assertEqual(manifest["validation"]["status"], "NOT_RECORDED")


if __name__ == "__main__":
    unittest.main()

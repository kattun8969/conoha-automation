from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from site_runtime import Site, atomic_json
from work_tracking import WORK_COLUMNS, WorkTracker, cron_health


class TrackingTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.site = Site.__new__(Site)
        self.site.name = "minna"
        self.site.state = Path(temporary.name)
        self.site.store_row = Mock()
        self.site.retry_work = False
        self.site.tracker = WorkTracker(self.site, atomic_json)

    def test_retry_cap_keeps_next_work_independent_and_new_revision_reopens(self):
        inbox = self.site.github_inbox = Mock()
        client = inbox.return_value
        client.packages.return_value = {"broken": {"version": "a"}, "working": {"version": "b"}}
        client.fingerprint.side_effect = lambda files: files["version"]
        client.ready_zip.side_effect = lambda files: self.fetch(files["version"])
        self.site.ingest_package = Mock(side_effect=self.save_draft)
        for _ in range(4):
            self.site.ingest_github(1, None)
        tracker = self.site.tracker
        self.assertEqual(tracker.load("broken")["attempts"], 3)
        self.assertEqual(tracker.load("working")["wp_id"], 42)
        self.assertEqual(tracker.load("working")["image_count"], 2)
        self.site.ingest_package.assert_called_once()
        client.packages.return_value["broken"]["version"] = "c"
        self.site.ingest_github(1, None)
        self.assertEqual(tracker.load("broken")["attempts"], 4)

    @staticmethod
    def fetch(revision):
        if revision in ("a", "c"):
            raise ValueError("missing_image")
        return b"data"

    def save_draft(self, data, sha):
        atomic_json(self.site.state / f"{sha}.json", {"id": 42, "status": "draft", "image_count": 2})
        return 42

    def test_sheet_failure_keeps_local_result_and_flush_delivers_it(self):
        self.site.store_row.side_effect = [RuntimeError("offline"), None]
        tracker = self.site.tracker
        row = tracker.load("project-123")
        tracker.update(row, status="受付済み", source="manual")
        self.assertFalse(tracker.load("project-123")["synced"])
        tracker.flush()
        self.assertTrue(tracker.load("project-123")["synced"])
        self.site.store_row.assert_called_with(
            "project-123", ["受付済み", "", 0, "manual", "", "", "", "", "", "", row["updated_jst"]],
            tab="ConoHa work minna", marker="conoha-work:v1:minna", columns=WORK_COLUMNS,
        )

    def test_cron_health_distinguishes_recent_error_and_stale_heartbeat(self):
        now = datetime.fromisoformat("2026-12-03T18:00:00+09:00")
        rows = [["cron:ingest", "エラー", "2026-12-03T17:55:00+09:00"],
                ["cron:report", "完了", "2026-12-02T03:22:00+09:00"]]
        self.assertEqual(cron_health(rows, now), {"ingest": "エラー", "report": "稼働途絶"})

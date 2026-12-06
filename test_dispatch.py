import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from dispatch import run_item, validate


class TestDispatch(TestCase):
    def test_requires_review_and_rejects_command_fields(self):
        job = {"id": "now-release", "site": "minna", "operation": "publish_draft",
               "attempt": 1, "package_sha": "a" * 64, "post_id": 83, "slug": "article", "approved": True}
        validate(job)
        for unsafe in ({**job, "approved": False}, {**job, "command": "php"}, {**job, "post_id": True}):
            with self.assertRaises(ValueError):
                validate(unsafe)

    def test_duplicate_failed_attempt_then_corrected_attempt_and_duplicate_success(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            for name in ("locks", "common-releases", "state"):
                (base / name).mkdir()
            site = SimpleNamespace(root=base, state=base / "state", name="minna",
                                   domain="kajiplus.info", settings={"mode": "active"},
                                   store_row=lambda *args, **kwargs: None)
            job = {"id": "now-release", "site": "minna", "operation": "intake", "attempt": 1,
                   "package": "article", "package_sha": "a" * 64, "slug": "article"}
            receipt = site.state / "work/now-release.json"
            with patch("dispatch.package_operation", side_effect=[ValueError("slug_conflict"),
                       {"id": 83, "status": "draft"}]) as process:
                run_item(site, base, job, None, "a" * 40)
                self.assertEqual(json.loads(receipt.read_bytes())["error"], "slug_conflict")
                run_item(site, base, job, None, "b" * 40)
                self.assertEqual(process.call_count, 1)
                retry = {**job, "attempt": 2, "slug": "corrected"}
                run_item(site, base, retry, None, "c" * 40)
                run_item(site, base, retry, None, "c" * 40)
                self.assertEqual(process.call_count, 2)
                state = json.loads(receipt.read_bytes())
                self.assertEqual((state["attempts"], state["wp_id"], state["status"]), (2, 83, "検証待ち"))

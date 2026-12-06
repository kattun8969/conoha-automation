from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import Mock, patch

from editorial_ledger import rows_from_log
from mynewgear_editorial import run, source, validate_job


class PrivateEditorialTests(unittest.TestCase):
    def setUp(self):
        self.job = {"id": "edit-case-v1", "slug": "case", "action": "rewrite", "post_id": 401,
                    "section": "card", "body": {"path": "editorial/minna/case/card.html", "sha": "a" * 40}}

    def test_private_source_is_bound_to_site_and_slug(self):
        github = Mock(site="minna")
        self.assertEqual(validate_job(self.job, "minna", True), self.job)
        source(github, "b" * 40, self.job, self.job["body"], 90)
        github.file.assert_called_once_with("editorial/minna/case/card.html", "b" * 40, 90, "a" * 40)
        for path in ("editorial/trunkroom/case/card.html", "editorial/minna/other/card.html",
                     "editorial/minna/case/../other/card.html"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                source(github, "b" * 40, self.job, {"path": path, "sha": "a" * 40}, 90)

    def test_existing_non_gear_content_requires_local_section_or_attachment(self):
        for change in ({"section": None}, {"action": "publish_draft"}, {"products": ["boss"]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_job({**self.job, **change}, "minna", True)

    @patch("mynewgear_editorial.submit", return_value={"status": "error", "reason": "wordpress_concurrent_edit"})
    @patch("mynewgear_editorial.GitHub")
    def test_unmodified_job_is_quarantined_and_opt_in_is_required(self, github, submit):
        with TemporaryDirectory() as folder:
            home = Path(folder)
            config = home / "minna-system/config"
            config.mkdir(parents=True)
            (home / "automation-common").mkdir()
            settings = config / "common-runtime.json"
            settings.write_text(json.dumps({"mode": "active", "wp_user_id": 1}))
            with self.assertRaisesRegex(ValueError, "private_queue_writes_disabled"):
                run(home, True, None, None, "minna", True)
            settings.write_text(json.dumps({"mode": "active", "wp_user_id": 1, "editorial_private_enabled": True}))
            github.return_value.get.side_effect = lambda path: {"visibility": "private"} if not path else {"sha": "b" * 40}
            github.return_value.file.return_value = json.dumps({"schema": 1, "site": "minna", "jobs": [self.job]})
            for _ in range(2):
                self.assertEqual(run(home, True, None, None, "minna", True), 1)
            self.assertEqual(run(home, True, None, None, "minna", True), 1)
            self.assertEqual(run(home, True, "edit-case-v1", None, "minna", True), 1)
            self.assertEqual(submit.call_count, 2)
            path = home / "minna-system/common-runtime-state/editorial/receipts/edit-case-v1.json"
            receipt = json.loads(path.read_bytes())
            self.assertEqual(receipt["attempts"], 2)
            self.assertTrue(receipt["quarantined"])
            self.assertEqual(rows_from_log([json.dumps(receipt)], "minna")[0][3], 2)
            self.assertEqual(rows_from_log([json.dumps(receipt)], "trunkroom"), [])

"""Offline fault-injection tests for verified WordPress writes vs receipt failures."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from dispatch import run_item, package_operation
from site_runtime import Site

SHA = "a" * 64
DRAFT = {"id": 83, "status": "draft", "snapshot": "b" * 64}
PUBLISHED = {**DRAFT, "status": "publish", "url": "https://trunkroom-navi.click/article/"}
JOB = {"id": "now-receipt-test", "site": "trunkroom", "operation": "publish_draft",
       "attempt": 1, "package_sha": SHA, "post_id": 83, "slug": "article", "approved": True}

def limit():
    # Deliberately fake URL. Diagnostic result must never expose it.
    return HTTPError("https://example.invalid/private", 429, "Too Many Requests", {}, None)

class FakeSite:
    publish_final = Site.publish_final
    name = "trunkroom"
    domain = "trunkroom-navi.click"
    settings = {"mode": "active", "publish_enabled": False}
    def __init__(self, base, fail_stage):
        self.root = base
        self.state = base / "state"
        for p in (self.state, base / "locks", base / "common-releases"):
            p.mkdir()
        self.receipt = self.state / (SHA + ".json")
        self.receipt.write_text(json.dumps(DRAFT))
        self.fail_stage = fail_stage
        self.calls = []
        self.wp_state = "draft"
        self.local_sheet = {}
    def require_sheet(self): pass
    def wordpress(self, verb, payload):
        self.calls.append(verb)
        if verb == "publish":
            self.wp_state = "publish"
        elif verb != "verify_release" or self.wp_state != "publish":
            raise RuntimeError("publication_state_changed")
        if payload["id"] != 83 or payload["expected_slug"] != "article" or payload["snapshot"] != DRAFT["snapshot"]:
            raise RuntimeError("draft_changed")
        return PUBLISHED.copy()
    def store_row(self, key, values, *, tab=None, **kwargs):
        if tab:
            return
        stage = "sheets_package" if key == SHA else "sheets_published"
        if self.fail_stage == stage:
            raise limit()
        self.local_sheet[key] = values
    def public(self, stage, *args):
        if self.fail_stage == stage:
            raise limit()

class PublicationReceiptTests(TestCase):
    def test_post_write_rate_limit_defers_without_second_publish(self):
        for stage, public, ledger, service in [
            ("first_public", False, "pending", "public_html"),
            ("sheets_package", True, "pending", "google_sheets"),
            ("sheets_published", True, "pending", "google_sheets"),
            ("final_public", False, "verified", "public_html"),
        ]:
            with self.subTest(stage=stage), TemporaryDirectory() as folder:
                base = Path(folder)
                site = FakeSite(base, stage)
                with patch("site_runtime.verify_public", side_effect=lambda *a: site.public("first_public", *a)), \
                     patch("dispatch.verify_public", side_effect=lambda *a: site.public("final_public", *a)):
                    run_item(site, base, JOB, None, "a" * 40)
                    row = json.loads((site.state / "work" / (JOB["id"] + ".json")).read_text())
                    self.assertEqual(site.wp_state, "publish")
                    self.assertEqual(site.calls.count("publish"), 1)
                    self.assertEqual(row["status"], "検証待ち")
                    self.assertEqual(row["wp_status"], "publish")
                    self.assertEqual(row["error"], "http_429")
                    result = json.loads(row["result"])
                    self.assertEqual(result["stage"], stage)
                    self.assertEqual(result["service"], service)
                    self.assertEqual(result["public_verified"], public)
                    self.assertEqual(result["ledger_sync"], ledger)
                    self.assertNotIn("example.invalid", row["result"])
                    # Cron and ordinary changed-attempt replay cannot write again.
                    run_item(site, base, JOB, None, "a" * 40)
                    run_item(site, base, {**JOB, "attempt": 2}, None, "b" * 40)
                    self.assertEqual(site.calls.count("publish"), 1)
                    # Simulate separately authorized reconciliation after cooldown.
                    # Only verification + idempotent ledger writes; no publish verb.
                    site.fail_stage = None
                    result = package_operation(site, {**JOB, "id": "now-reconcile-test"})
                    self.assertEqual(result["status"], "publish")
                    self.assertEqual(site.calls.count("publish"), 1)
                    self.assertIn(SHA, site.local_sheet)
                    self.assertIn("published:" + SHA, site.local_sheet)

    def test_prewrite_sheet_limit_not_claimed_as_publish(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            site = FakeSite(base, None)
            with patch.object(site, "require_sheet", side_effect=limit()):
                run_item(site, base, JOB, None, "a" * 40)
            row = json.loads((site.state / "work" / (JOB["id"] + ".json")).read_text())
            self.assertEqual(row["status"], "エラー")
            self.assertEqual(row["error"], "http_429")
            self.assertEqual(site.calls, [])
            self.assertEqual(site.wp_state, "draft")

    def test_confirmed_checkpoint_mismatch_never_republishes(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            site = FakeSite(base, "first_public")
            with patch("site_runtime.verify_public", side_effect=limit()):
                run_item(site, base, JOB, None, "a" * 40)
            checkpoint = site.state / ("publish-confirmed-" + SHA + ".json")
            state = json.loads(checkpoint.read_text())
            state["snapshot"] = "c" * 64
            checkpoint.write_text(json.dumps(state))
            with self.assertRaisesRegex(ValueError, "publication_checkpoint_mismatch"):
                package_operation(site, {**JOB, "id": "now-reconcile-test"})
            self.assertEqual(site.calls.count("publish"), 1)

    def test_unapproved_target_does_not_use_checkpoint(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            site = FakeSite(base, None)
            with self.assertRaisesRegex(ValueError, "dispatch_approval_required"):
                package_operation(site, {**JOB, "approved": False})
            self.assertEqual(site.calls, [])

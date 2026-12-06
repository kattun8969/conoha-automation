"""Regression tests for the temporary hold; never connect to production."""
import contextlib
import io
import json
import sys
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import dispatch
import site_runtime
import mynewgear_editorial as editorial


class MigrationHoldTests(unittest.TestCase):
    def test_all_sites_deny_mutating_tasks_before_site_access(self):
        for site in site_runtime.SITES:
            for task in ("init-sheet", "ingest", "publish"):
                with self.subTest(site=site, task=task), patch.object(
                    sys, "argv", ["site_runtime.py", site, task]
                ), patch.object(site_runtime, "Site") as constructor, contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(site_runtime.main(), 77)
                    self.assertIn("governance_migration_hold", output.getvalue())
                    constructor.assert_not_called()

    def test_wordpress_denies_all_non_allowlisted_verbs_before_subprocess(self):
        for verb in ("draft", "publish", "edit", "restore", "unknown"):
            with self.subTest(verb=verb), patch.object(site_runtime.subprocess, "run") as run:
                with self.assertRaisesRegex(PermissionError, "governance_migration_hold"):
                    site_runtime.Site.wordpress(object(), verb, {})
                run.assert_not_called()

    def test_dispatch_does_not_construct_site_or_fetch_queue(self):
        with patch.object(dispatch, "Site") as site, patch.object(dispatch, "GitHub") as github, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dispatch.main(), 77)
            site.assert_not_called()
            github.assert_not_called()

    def test_editorial_cli_and_direct_wp_are_held(self):
        with patch.object(editorial, "run") as run, patch.object(editorial.subprocess, "run") as subprocess_run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(editorial.main(), 77)
            run.assert_not_called()
            with self.assertRaisesRegex(PermissionError, "governance_migration_hold"):
                editorial.wp(None, None, None, {})
            subprocess_run.assert_not_called()

    def test_monitoring_check_and_report_remain_available(self):
        for name in site_runtime.SITES:
            for task in ("check", "report"):
                with self.subTest(site=name, task=task), tempfile.TemporaryDirectory() as root:
                    home = Path(root)
                    state = home / "state"
                    state.mkdir()
                    (home / "automation-common").mkdir()
                    site = Mock(home=home, state=state, name=name, domain=name, settings={"mode": "monitor"})
                    site.name = name
                    site.check.return_value = {"wordpress": "ok"}
                    site.report.return_value = {"periods": 1}
                    with patch.object(sys, "argv", ["site_runtime.py", name, task]), patch.object(site_runtime, "Site", return_value=site), contextlib.redirect_stdout(io.StringIO()) as monitor_output:
                        self.assertEqual(site_runtime.main(), 0, monitor_output.getvalue())
                    getattr(site, task).assert_called_once()
                    if task == "check":
                        site.record_job_result.assert_called_once_with("check", {"wordpress": "ok"}, True)
                    site.ingest.assert_not_called()
                    site.publish.assert_not_called()


    def test_check_receipt_proves_hold_without_sensitive_data(self):
        site = Mock()
        site_runtime.Site.record_job_result(site, "check", {"wordpress": "ok"}, True)
        key, values = site.store_row.call_args.args
        self.assertEqual(key, "job:check")
        receipt = json.loads(values[0])
        self.assertIs(receipt["migration_hold"], True)
        self.assertEqual(receipt["status"], "ok")
        self.assertNotIn("wordpress", receipt)

    @unittest.skipUnless(shutil.which("php"), "PHP unavailable locally; required by ConoHa launcher")
    def test_php_hold_in_release_gate(self):
        root = Path(__file__).resolve().parent
        for args in (
            ["-l", "wordpress_job.php"],
            ["-l", "mynewgear-editorial/mynewgear_editorial.php"],
            ["test-migration-hold.php"],
            *(["test-migration-hold.php", verb] for verb in ("draft", "publish", "restore", "edit", "unknown", "")),
        ):
            with self.subTest(args=args):
                subprocess.run(["php", *args], cwd=root, check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()

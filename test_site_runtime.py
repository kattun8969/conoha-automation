from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
import zipfile

from pack_article import pack
from site_runtime import Site, digest, unpack


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.html = self.root / "body.html"
        self.html.write_text('<p>本文</p><img src="images/cover.webp">', encoding="utf-8")
        (self.root / "cover.webp").write_bytes(b"RIFF1234WEBP5678")
        self.output = self.root / "sample.ready.zip"
        pack("trunkroom", "sample", "記事", self.html, self.root, "cover.webp", self.output)

    def test_pack_and_validate(self):
        directory = self.root / "result"
        directory.mkdir()
        doc = unpack(self.output.read_bytes(), directory)
        self.assertEqual(doc["site"], "trunkroom")
        self.assertEqual(doc["featured_image"], "cover.webp")
        self.assertIn("asset://cover.webp", (directory / "article.html").read_text())

    def test_pack_rewrites_relative_image_and_preserves_remote_image(self):
        self.html.write_text(
            '<img src="./cover.webp"><img src="https://example.com/remote.webp">',
            encoding="utf-8",
        )
        output = self.root / "relative.ready.zip"
        pack("trunkroom", "relative", "記事", self.html, self.root, None, output)
        directory = self.root / "relative"
        directory.mkdir()
        unpack(output.read_bytes(), directory)
        self.assertEqual(
            (directory / "article.html").read_text(encoding="utf-8"),
            '<img src="asset://cover.webp"><img src="https://example.com/remote.webp">',
        )

    def test_pack_does_not_leave_zip_when_relative_image_is_missing(self):
        self.html.write_text('<img src="missing.webp">', encoding="utf-8")
        output = self.root / "missing.ready.zip"
        with self.assertRaisesRegex(ValueError, "missing_or_oversized_asset: missing.webp"):
            pack("trunkroom", "missing", "記事", self.html, self.root, None, output)
        self.assertFalse(output.exists())

    def test_archive_cannot_escape_inbox(self):
        with zipfile.ZipFile(self.output, "a") as archive:
            archive.writestr("../unexpected", "content")
        with self.assertRaises(ValueError):
            unpack(self.output.read_bytes(), self.root)

    def test_ingest_retries_sheet_only_with_wordpress_readback_then_skips(self):
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.domain = "trunkroom-navi.click"
        site.config = self.root
        site.state = self.root
        site.settings = {}
        data = self.output.read_bytes()
        sha = digest(data)
        site.drive_files = Mock(return_value=[
            {"name": self.output.name, "size": len(data), "id": "drive-id", "sha256Checksum": sha},
        ])
        site.require_sheet = Mock()
        site.google = Mock(return_value=data)
        site.wordpress = Mock(return_value={"id": 123, "status": "draft", "snapshot": "verified"})
        site.store_row = Mock(side_effect=[RuntimeError(), None, None])
        with self.assertRaises(RuntimeError):
            site.ingest()
        self.assertFalse((self.root / f"{sha}.json").exists())
        self.assertEqual(site.ingest(), {"processed": 1, "draft_ids": [123]})
        self.assertEqual(site.ingest(), {"processed": 0, "draft_ids": []})
        self.assertEqual(site.wordpress.call_count, 2)
        self.assertEqual(site.ingest(sha), {"processed": 1, "draft_ids": [123]})
        with self.assertRaisesRegex(ValueError, "expected_drive_package_missing"):
            site.ingest("b" * 64)

    def test_invalid_drive_inputs_do_not_block_valid_package(self):
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.config = self.root
        site.state = self.root
        site.settings = {"batch_limit": 1}
        valid = self.output.read_bytes()
        invalid = b"not a zip"
        bad_sha, good_sha = digest(invalid), digest(valid)
        site.drive_files = Mock(return_value=[
            {"name": "bad-meta.ready.zip", "size": 0, "id": "metadata"},
            {"name": "bad-zip.ready.zip", "size": len(invalid), "id": "bad", "sha256Checksum": bad_sha},
            {"name": "valid.ready.zip", "size": len(valid), "id": "valid", "sha256Checksum": good_sha},
        ])
        site.require_sheet = Mock()
        site.google = Mock(side_effect=[invalid, valid])
        site.ingest_package = Mock(return_value=123)
        result = site.ingest()
        self.assertEqual(result["draft_ids"], [123])
        self.assertEqual(len(result["drive_errors"]), 2)
        site.ingest_package.assert_called_once_with(valid, good_sha)

    def test_targeted_bad_drive_input_still_fails(self):
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.config = self.root
        site.state = self.root
        site.settings = {}
        data = b"bad zip"
        sha = digest(data)
        site.drive_files = Mock(return_value=[
            {"name": "bad.ready.zip", "size": len(data), "id": "bad", "sha256Checksum": sha},
        ])
        site.require_sheet = Mock()
        site.google = Mock(return_value=data)
        site.ingest_package = Mock()
        with self.assertRaises(zipfile.BadZipFile):
            site.ingest(sha)
        site.ingest_package.assert_not_called()

    def test_job_result_records_only_safe_summary(self):
        site = Site.__new__(Site)
        site.store_row = Mock()
        site.record_job_result("ingest", {"processed": 1, "draft_ids": [123],
                               "drive_errors": [{"error": "private details"}],
                               "unrecognized": "private token"}, False)
        key, values = site.store_row.call_args.args
        import json
        receipt = json.loads(values[0])
        self.assertEqual(key, "job:ingest")
        self.assertEqual(receipt["status"], "error")
        self.assertEqual(receipt["processed"], 1)
        self.assertEqual(receipt["draft_ids"], [123])
        self.assertEqual(receipt["drive_errors"], 1)
        self.assertNotIn("private", values[0])
        self.assertTrue(receipt["at"].endswith("+09:00"))

    def test_job_failure_does_not_include_exception_message(self):
        site = Site.__new__(Site)
        site.store_row = Mock()
        site.record_job_result("report", {}, False, RuntimeError("secret"))
        key, values = site.store_row.call_args.args
        self.assertEqual(key, "job:report")
        self.assertIn("RuntimeError", values[0])
        self.assertNotIn("secret", values[0])

    def test_sheet_reuses_key_and_does_not_write_without_marker(self):
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.sheets_values = Mock(return_value=[])
        with self.assertRaises(ValueError):
            site.store_row("approved", ["draft", 34])
        self.assertEqual(site.sheets_values.call_count, 1)
        site.require_sheet = Mock()
        site.sheets_values = Mock(side_effect=[[["approved"]], {}, [["approved", "draft", 34]]])
        site.store_row("approved", ["draft", 34])
        self.assertEqual(site.sheets_values.call_args.args[1], "A3:L3")

    def test_sheet_readback_uses_unformatted_numeric_values(self):
        site = Site.__new__(Site)
        site.google = Mock(return_value={"values": [["hash", "draft", 123]]})
        self.assertEqual(site.sheets_values("ConoHa v1 trunkroom", "A3:L3"),
                         [["hash", "draft", 123]])
        self.assertIn("valueRenderOption=UNFORMATTED_VALUE", site.google.call_args.args[1])

    def test_publish_requires_site_opt_in(self):
        site = Site.__new__(Site)
        site.settings = {}
        with self.assertRaises(ValueError):
            site.publish("a" * 64)


    def test_trunkroom_publish_only_explicit_matching_approved_draft(self):
        import json
        from unittest.mock import patch
        site = Site.__new__(Site)
        site.name, site.domain, site.state = "trunkroom", "trunkroom-navi.click", self.root
        site.settings = {"publish_enabled": False}
        sha = "a" * 64
        (self.root / (sha + ".json")).write_text(json.dumps({"id": 83, "status": "draft", "snapshot": "verified"}))
        site.wordpress = Mock(return_value={"id": 83, "status": "publish", "snapshot": "verified", "url": "https://trunkroom-navi.click/article/"})
        site.store_row = Mock()
        for kwargs in ({}, {"expected_slug": "article"}, {"expected_slug": "article", "approved_post_id": True}):
            with self.assertRaisesRegex(ValueError, "auto_publish_disabled"):
                site.publish_final(sha, **kwargs)
        with self.assertRaisesRegex(ValueError, "dispatch_post_id_mismatch"):
            site.publish_final(sha, expected_slug="article", approved_post_id=84)
        site.wordpress.assert_not_called()
        with patch("site_runtime.verify_public"):
            self.assertEqual(site.publish_final(sha, expected_slug="article", approved_post_id=83), 83)
        self.assertEqual(site.wordpress.call_args.args[1]["expected_slug"], "article")
        self.assertFalse(site.settings["publish_enabled"])

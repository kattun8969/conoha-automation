import base64
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from github_intake import GitHubInbox
from site_runtime import Site, digest, unpack


class GitHubIntakeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.inbox = GitHubInbox.__new__(GitHubInbox)
        self.inbox.branch = "trunkroom-intake"
        self.inbox.verify_private = False
        self.blobs = {}
        self.inbox.get = Mock(side_effect=self.api)
        self.image = b"RIFF1234WEBP5678"
        self.body = b'<p>Draft only</p><img src="asset://cover.webp" alt="">'
        self.make_package(self.body)

    def make_package(self, body):
        manifest = {
            "schema": 1, "status": "draft", "site": "trunkroom", "slug": "example",
            "title": "Example", "sha256": digest(body), "featured_image": "cover.webp",
            "assets": [{"filename": "cover.webp", "sha256": digest(self.image)}],
        }
        self.files = {}
        for name, data in {
            "article.json": json.dumps(manifest).encode(), "article.html": body,
            "cover.webp.b64": base64.b64encode(self.image),
        }.items():
            sha = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
            self.blobs[sha] = data
            self.files[name] = {"sha": sha, "size": len(data), "type": "blob", "mode": "100644"}

    def api(self, path, limit=None):
        if path == "/ref/heads/trunkroom-intake":
            return {"object": {"sha": "1" * 40}}
        if path == "/commits/" + "1" * 40:
            return {"tree": {"sha": "2" * 40}}
        if path == "/trees/" + "2" * 40 + "?recursive=1":
            return {"truncated": False, "tree": [
                {**entry, "path": f"inbox/example/{name}"} for name, entry in self.files.items()
            ] + [{**self.files["article.html"], "path": "inbox/unready/article.html"}]}
        data = self.blobs[path.split("/")[-1]]
        return {"encoding": "base64", "content": base64.encodebytes(data).decode()}

    def test_pinned_tree_blob_validation_and_deterministic_package(self):
        self.assertEqual(set(self.inbox.packages()), {"example"})
        data = self.inbox.ready_zip(self.files)
        self.assertEqual(data, self.inbox.ready_zip(dict(reversed(list(self.files.items())))))
        self.assertEqual(unpack(data, self.root)["slug"], "example")
        self.assertEqual((self.root / "article.html").read_bytes(), self.body)
        self.assertEqual((self.root / "cover.webp").read_bytes(), self.image)
        self.blobs[self.files["article.html"]["sha"]] = self.body.replace(b"Draft", b"Other")
        with self.assertRaisesRegex(ValueError, "github_intake_blob_mismatch"):
            self.inbox.ready_zip(self.files)

    def test_refuses_executable_entries_and_active_html(self):
        self.files["article.html"]["mode"] = "120000"
        with self.assertRaisesRegex(ValueError, "github_intake_invalid_file"):
            self.inbox.ready_zip(self.files)
        self.make_package(b'<a href="java&#9;script:alert(1)">click</a>')
        with self.assertRaisesRegex(ValueError, "github_intake_active_attribute"):
            self.inbox.ready_zip(self.files)

    def test_retry_reuses_existing_draft_path_and_then_skips(self):
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.domain = "trunkroom-navi.click"
        site.config = self.root
        site.state = self.root
        site.settings = {"batch_limit": 1}
        (self.root / "github-intake.token").touch()
        site.github_inbox = Mock(return_value=self.inbox)
        site.require_sheet = Mock()
        site.ingest_drive = Mock(return_value=[])
        site.wordpress = Mock(return_value={"status": "draft", "id": 123, "snapshot": "verified"})
        site.store_row = Mock(side_effect=[RuntimeError(), None])

        self.assertEqual(site.ingest(github_inbox_id="example")["processed"], 0)
        self.assertEqual(site.ingest(github_inbox_id="example"), {"processed": 1, "draft_ids": [123]})
        self.assertEqual(site.ingest(), {"processed": 0, "draft_ids": []})
        self.assertEqual(site.wordpress.call_count, 2)
        self.assertEqual(site.wordpress.call_args_list[0].args[1]["sha"],
                         site.wordpress.call_args_list[1].args[1]["sha"])
        site.ingest_drive.assert_called_once_with(1, None)
        sha = site.wordpress.call_args.args[1]["sha"]
        self.assertEqual(site.store_row.call_args.args, (sha, ["draft", 123]))
        self.assertTrue((self.root / f"{sha}.json").is_file())

    def test_additional_sites_require_explicit_private_intake(self):
        token = self.root / "github-intake.token"
        token.write_text("test_token_" * 3)
        token.chmod(0o600)
        for name in ("mynewgear", "minna"):
            with self.subTest(site=name):
                site = Site.__new__(Site)
                site.name = name
                site.config = self.root
                site.settings = {}
                self.assertFalse(site.github_intake_enabled())
                site.settings["github_intake_repository"] = f"{name}-drafts"
                self.assertTrue(site.github_intake_enabled())
                inbox = site.github_inbox()
                self.assertEqual(inbox.branch, f"{name}-intake")
                self.assertTrue(inbox.repository_url.endswith(f"/kattun8969/{name}-drafts"))
                inbox.request = Mock(return_value={"visibility": "public"})
                inbox.get = Mock(side_effect=AssertionError("must refuse before reading branch"))
                with self.assertRaisesRegex(ValueError, "github_intake_repository_not_private"):
                    inbox.packages()
                inbox.get.assert_not_called()
                inbox.request.return_value = {"visibility": "private"}
                inbox.get.side_effect = lambda path: self.api(
                    path.replace(f"{name}-intake", "trunkroom-intake"))
                self.assertEqual(set(inbox.packages()), {"example"})
                inbox.get.assert_any_call(f"/ref/heads/{name}-intake")

    def test_drive_runs_without_github_access_and_takes_batch_priority(self):
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.config = self.root
        site.settings = {"batch_limit": 1}
        site.require_sheet = Mock()
        site.ingest_drive = Mock(return_value=[101])
        site.github_inbox = Mock(side_effect=AssertionError("should not open GitHub"))
        self.assertEqual(site.ingest(), {"processed": 1, "draft_ids": [101]})
        (self.root / "github-intake.token").touch()
        self.assertEqual(site.ingest(), {"processed": 1, "draft_ids": [101]})
        self.assertEqual(site.ingest("f" * 64), {"processed": 1, "draft_ids": [101]})
        site.github_inbox.assert_not_called()

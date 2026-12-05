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

    def test_site_specific_routes_and_opt_in(self):
        token = self.root / "github-intake.token"
        token.write_text("a" * 40)
        token.chmod(0o600)
        for name, repo, branch in (
            ("trunkroom", "trunkroom-growth", "trunkroom-intake"),
            ("mynewgear", "conoha-intake", "mynewgear-intake"),
            ("minna", "conoha-intake", "minna-intake"),
        ):
            with self.subTest(site=name):
                site = Site.__new__(Site)
                site.name = name
                site.config = self.root
                self.assertTrue(site.github_intake_enabled())
                inbox = site.github_inbox()
                self.assertEqual(inbox.api, f"https://api.github.com/repos/kattun8969/{repo}/git")
                self.assertEqual(inbox.branch, branch)
                inbox.get = Mock(side_effect=[
                    {"object": {"sha": "1" * 40}},
                    {"tree": {"sha": "2" * 40}},
                    {"truncated": False, "tree": []},
                ])
                self.assertEqual(inbox.packages(), {})
                self.assertEqual(inbox.get.call_args_list[0].args, (f"/ref/heads/{branch}",))
        token.unlink()
        self.assertFalse(site.github_intake_enabled())
        with self.assertRaises(KeyError):
            GitHubInbox(token, "unknown")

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
        site.ingest_drive = Mock(return_value=([], []))
        site.wordpress = Mock(return_value={"status": "draft", "id": 123, "snapshot": "verified"})
        def store(key, values, **kwargs):
            if len(key) == 64 and fail_first:
                fail_first.pop()
                raise RuntimeError()
        fail_first = [True]
        site.store_row = Mock(side_effect=store)

        self.assertEqual(site.ingest(github_inbox_id="example")["processed"], 0)
        self.assertEqual(site.ingest(github_inbox_id="example"), {"processed": 1, "draft_ids": [123]})
        self.assertEqual(site.ingest(), {"processed": 0, "draft_ids": []})
        self.assertEqual(site.wordpress.call_count, 2)
        self.assertEqual(site.wordpress.call_args_list[0].args[1]["sha"],
                         site.wordpress.call_args_list[1].args[1]["sha"])
        site.ingest_drive.assert_called_once_with(1, None)
        sha = site.wordpress.call_args.args[1]["sha"]
        site.store_row.assert_any_call(sha, ["draft", 123])
        work = json.loads((self.root / "work/example.json").read_bytes())
        self.assertEqual((work["wp_id"], work["attempts"], work["status"]), (123, 2, "検証待ち"))
        self.assertTrue((self.root / f"{sha}.json").is_file())

    def test_conflicting_slug_is_quarantined_until_explicit_retry(self):
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.state = self.root
        site.github_inbox = Mock(return_value=self.inbox)
        site.ingest_package = Mock(side_effect=RuntimeError("slug_conflict"))
        site.store_row = Mock()
        self.assertEqual(site.ingest_github(1, None)[1][0]["error"], "slug_conflict")
        self.assertEqual(site.ingest_github(1, None), ([], []))
        self.assertEqual(site.ingest_package.call_count, 1)
        site.ingest_github(1, "example")
        self.assertEqual(site.ingest_package.call_count, 2)
        row = json.loads((self.root / "work/example.json").read_bytes())
        self.assertEqual((row["status"], row["attempts"], row["result"]),
                         ("エラー", 2, "review_package_and_target"))

    def test_drive_runs_without_github_access_and_takes_batch_priority(self):
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.config = self.root
        site.settings = {"batch_limit": 1}
        site.require_sheet = Mock()
        site.ingest_drive = Mock(return_value=([101], []))
        site.github_inbox = Mock(side_effect=AssertionError("should not open GitHub"))
        self.assertEqual(site.ingest(), {"processed": 1, "draft_ids": [101]})
        (self.root / "github-intake.token").touch()
        self.assertEqual(site.ingest(), {"processed": 1, "draft_ids": [101]})
        self.assertEqual(site.ingest("f" * 64), {"processed": 1, "draft_ids": [101]})
        site.github_inbox.assert_not_called()

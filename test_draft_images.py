import base64
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from zipfile import ZipFile

from draft_images import NAMES
from github_intake import GitHubInbox
from site_runtime import Site, digest, unpack


WEBP = base64.b64decode(
    "UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoBAAEAAUAmJaACdLoB+AADsAD+8ut//"
    "NgVzXPv9//S4P0uD9Lg/9KQAAA="
)


class DraftImageTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.doc = {
            "kind": "draft-images", "schema": 1, "site": "trunkroom", "post_id": 2618,
            "assets": [{"filename": "cover.webp", "sha256": digest(WEBP)}],
        }

    def zip(self, additional=None, image=WEBP):
        output = io.BytesIO()
        with ZipFile(output, "w") as archive:
            archive.writestr("article.json", json.dumps(self.doc))
            for asset in self.doc["assets"]:
                archive.writestr(asset["filename"], image)
            if additional:
                archive.writestr(additional, "<p>must not replace article</p>")
        return output.getvalue()

    def test_drive_image_job_calls_existing_wordpress_route_once(self):
        data = self.zip()
        sha = digest(data)
        site = Site.__new__(Site)
        site.name = "trunkroom"
        site.domain = "trunkroom-navi.click"
        site.state = self.root
        site.settings = {}
        site.wordpress = Mock(return_value={"id": 2618, "status": "draft",
                                            "images": {"cover.webp": {"id": 7, "url": "https://trunkroom-navi.click/cover.webp"}},
                                            "featured_media": 7})
        site.store_row = Mock()
        with self.assertRaisesRegex(ValueError, "draft_images_disabled"):
            site.ingest_package(data, sha)
        site.wordpress.assert_not_called()
        site.settings["draft_images_enabled"] = True
        self.assertEqual(site.ingest_package(data, sha), 2618)
        self.assertIsNone(site.ingest_package(data, sha))
        site.wordpress.assert_called_once()
        self.assertEqual(site.wordpress.call_args.args[0], "draft-images")
        receipt = json.loads((self.root / f"{sha}.json").read_bytes())
        self.assertEqual(receipt["images"]["cover.webp"]["id"], 7)
        self.assertEqual(receipt["image_count"], 1)

    def test_five_roles_and_slug_are_supported(self):
        self.doc.pop("post_id")
        self.doc["slug"] = "hasune-trunkroom"
        for role in sorted(NAMES - {"cover.webp"}):
            url = ("https://www.japantrunkroom.com/b-15000/" if role.endswith("-card.webp")
                   else "https://www.japantrunkroom.com/tokyo/hasune_00601-st/")
            self.doc["assets"].append({"filename": role, "sha256": digest(WEBP), "link": url})
        self.assertEqual(unpack(self.zip(), self.root), self.doc)

    def test_rejects_body_extra_file_changed_image_and_wrong_destination(self):
        with self.assertRaisesRegex(ValueError, "invalid_image_zip_entries"):
            unpack(self.zip("article.html"), self.root)
        with self.assertRaisesRegex(ValueError, "image_media_hash_or_format"):
            unpack(self.zip(image=WEBP[:-1]), self.root)
        self.doc["assets"] = [{"filename": "station-map.webp", "sha256": digest(WEBP),
                               "link": "https://www.japantrunkroom.com/b-15000/"}]
        with self.assertRaisesRegex(ValueError, "invalid_image_link_role"):
            unpack(self.zip(), self.root)

    def test_github_image_archive_requires_private_inbox(self):
        inbox = GitHubInbox.__new__(GitHubInbox)
        files = {"article.json": json.dumps(self.doc).encode(), "cover.webp.b64": base64.b64encode(WEBP)}
        inbox.blob = Mock(side_effect=lambda data, size: data)
        inbox.require_private = Mock(side_effect=ValueError("github_intake_repository_not_private"))
        with self.assertRaisesRegex(ValueError, "github_intake_repository_not_private"):
            inbox.ready_zip(files)
        inbox.require_private.side_effect = None
        self.assertEqual(unpack(inbox.ready_zip(files), self.root), self.doc)

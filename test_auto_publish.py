import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile
from auto_publish import eligible, Identity
from site_runtime import Site


def package(**overrides):
    doc = dict(site="minna", slug="machine-example", title="Machine article", auto_publish=True)
    doc.update(overrides)
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr("article.json", json.dumps(doc))
    return stream.getvalue()


class AutoPublishTests(unittest.TestCase):
    def test_explicit_final_intent(self):
        self.assertTrue(eligible("minna", {"publish_enabled": True}, "release-example", package()))
        self.assertFalse(eligible("minna", {}, "example", package(auto_publish=False)))
        self.assertTrue(eligible("mynewgear", {"publish_enabled": True}, "release-example", package(site="mynewgear")))
        for site, settings, name, data in [
            ("mynewgear", {"publish_enabled": True}, "release-example", package()),
            ("trunkroom", {"publish_enabled": True}, "release-example", package(site="trunkroom")),
            ("minna", {}, "release-example", package()),
            ("minna", {"publish_enabled": True}, "release-test-example", package()),
            ("minna", {"publish_enabled": True}, "example", package()),
            ("minna", {"publish_enabled": True}, "release-example", package(title="非公開")),
            ("minna", {"publish_enabled": True}, "release-example", package(auto_publish="true")),
        ]:
            with self.subTest(name=name, site=site):
                with self.assertRaises(ValueError):
                    eligible(site, settings, name, data)

    def test_public_identity(self):
        parser = Identity(451)
        parser.feed('<body class="single postid-451">')
        self.assertTrue(parser.matched)
        parser = Identity(451)
        parser.feed('<body class="postid-4510"><article id="post-452">')
        self.assertFalse(parser.matched)

    def test_retry_after_public_verification_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Site.__new__(Site)
            site.name = "minna"
            site.domain = "kajiplus.info"
            site.settings = {"publish_enabled": True}
            site.state = Path(tmp)
            sha = "a" * 64
            draft = {"id": 451, "snapshot": "b" * 64, "status": "draft"}
            path = site.state / (sha + ".json")
            path.write_text(json.dumps(draft))
            result = {**draft, "status": "publish", "url": "https://kajiplus.info/example/"}
            site.wordpress = Mock(return_value=result)
            site.store_row = Mock()
            with patch("site_runtime.verify_public", side_effect=[ValueError("public_response_invalid"), None]):
                with self.assertRaises(ValueError):
                    site.publish_final(sha)
                self.assertEqual(json.loads(path.read_text()), draft)
                self.assertEqual(site.publish_final(sha), 451)
            self.assertEqual(json.loads(path.read_text()), result)
            self.assertEqual(site.wordpress.call_count, 2)
            self.assertEqual(site.wordpress.call_args.args[0], "publish")
            self.assertEqual(site.wordpress.call_args.args[1]["id"], 451)
            self.assertEqual(site.store_row.call_args_list[0].args, (sha, ["publish", 451]))

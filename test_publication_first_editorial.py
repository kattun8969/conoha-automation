import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("editorial", Path(__file__).parent / "mynewgear-editorial" / "mynewgear_editorial.py")
editorial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(editorial)

class PublicationFirstEditorialTests(unittest.TestCase):
    def test_ordinary_articles(self):
        for site in ("trunkroom", "mynewgear", "minna"):
            for action in ("rewrite", "edit_draft"):
                job = dict(id="edit-example", slug="ordinary-article", post_id=98765,
                           action=action, approved=True, title="Updated article", body="article.html")
                self.assertEqual(editorial.validate_job(job, site, True), job)
                with self.assertRaises(ValueError):
                    editorial.validate_job(dict(job, approved=False), site, True)

    def test_top_requires_section(self):
        job = dict(id="edit-top", slug="home", post_id=98765, action="rewrite_top",
                   approved=True, body="article.html")
        with self.assertRaises(ValueError):
            editorial.validate_job(job, "trunkroom", True)

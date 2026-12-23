import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from dispatch import package_operation, run_item, validate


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


    def test_trunkroom_dispatch_requires_approval_and_exact_id(self):
        with TemporaryDirectory() as folder:
            state = Path(folder)
            sha = "a" * 64
            receipt_file = state / (sha + ".json")
            draft = {"id": 83, "status": "draft", "snapshot": "verified"}
            published = {**draft, "status": "publish", "url": "https://trunkroom-navi.click/article/"}
            receipt_file.write_text(json.dumps(draft))
            site = SimpleNamespace(name="trunkroom", domain="trunkroom-navi.click", state=state,
                                   settings={"publish_enabled": False}, require_sheet=Mock(),
                                   wordpress=Mock(return_value=published))
            site.publish_final = Mock(side_effect=lambda *args, **kwargs: receipt_file.write_text(json.dumps(published)))
            job = {"id": "now-release", "site": "trunkroom", "operation": "publish_draft",
                   "attempt": 1, "package_sha": sha, "post_id": 83, "slug": "article", "approved": True}
            with self.assertRaisesRegex(ValueError, "dispatch_approval_required"):
                package_operation(site, {**job, "approved": False})
            with self.assertRaisesRegex(ValueError, "dispatch_post_id_mismatch"):
                package_operation(site, {**job, "post_id": 84})
            site.publish_final.assert_not_called()
            with patch("dispatch.verify_public"):
                result = package_operation(site, job)
                self.assertEqual(result["status"], "publish")
                site.publish_final.assert_called_once_with(sha, expected_slug="article", approved_post_id=83)
                package_operation(site, job)
                self.assertEqual(site.publish_final.call_count, 1)
            self.assertFalse(site.settings["publish_enabled"])


    def test_area_category_repair_is_site_and_post_scoped(self):
        with TemporaryDirectory() as folder:
            state = Path(folder)
            sha = "a" * 64
            receipt = {"id": 83, "status": "publish", "snapshot": "verified", "url": "https://trunkroom-navi.click/article/"}
            (state / (sha + ".json")).write_text(json.dumps(receipt))
            site = SimpleNamespace(name="trunkroom", domain="trunkroom-navi.click", state=state,
                                   require_sheet=Mock(), wordpress=Mock(return_value={**receipt, "category": "area"}))
            job = {"id": "now-category", "site": "trunkroom", "operation": "set_area_category", "attempt": 1,
                   "package_sha": sha, "post_id": 83, "slug": "article", "approved": True}
            validate(job)
            for bad in ({**job, "site": "minna"}, {**job, "approved": False}, {**job, "extra": "x"}):
                with self.assertRaises(ValueError):
                    validate(bad)
            with self.assertRaisesRegex(ValueError, "dispatch_category_target"):
                package_operation(site, {**job, "post_id": 84})
            site.wordpress.assert_not_called()
            with patch("dispatch.verify_public"):
                result = package_operation(site, job)
            self.assertEqual(result["category"], "area")
            site.wordpress.assert_called_once_with("set_area_category", {**receipt, "sha": sha, "domain": site.domain, "expected_slug": "article"})


    def test_edited_area_category_requires_verified_published_journal(self):
        with TemporaryDirectory() as folder:
            state=Path(folder)
            (state/'editorial').mkdir()
            sha='a'*64
            receipt={'id':83,'status':'publish','snapshot':'old','url':'https://trunkroom-navi.click/article/'}
            (state/(sha+'.json')).write_text(json.dumps(receipt))
            job={'id':'now-category-edit','site':'trunkroom','operation':'set_edited_area_category','attempt':1,
                 'package_sha':sha,'post_id':83,'slug':'article','approved':True,'job':'edit-article','editorial_sha':'b'*64}
            journal={'status':'verified','id':83,'job_sha':'b'*64,'job':{'id':'edit-article','post_id':83,'slug':'article','approved':True,'action':'rewrite'},
                     'after':{'post_name':'article','post_title':'Article','post_status':'publish','featured':4,'post_content':'body'}}
            jp=state/'editorial/edit-article.json'
            jp.write_text(json.dumps(journal))
            site=SimpleNamespace(name='trunkroom',domain='trunkroom-navi.click',state=state,require_sheet=Mock(),wordpress=Mock(side_effect=[
                {'id':83,'status':'publish','snapshot':'c'*64},{'id':83,'status':'publish','category':'area','url':receipt['url']}]))
            validate(job)
            with self.assertRaises(ValueError): validate({**job,'site':'minna'})
            with self.assertRaises(ValueError): validate({**job,'approved':False})
            with patch('dispatch.verify_public'): self.assertEqual(package_operation(site,job)['category'],'area')
            self.assertEqual(site.wordpress.call_args_list[1][0][1]['snapshot'],'c'*64)
            jp.write_text(json.dumps({**journal,'status':'pending'}))
            with self.assertRaisesRegex(ValueError,'journal_mismatch'): package_operation(site,job)

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from dispatch import validate, refresh_verified_editorial_receipt, package_operation

SHA = "a"*64
JOB_SHA = "b"*64
JOB = {"id": "now-reviewed-test", "site": "trunkroom", "attempt": 1,
       "operation":"publish_edited_draft","package_sha":SHA,
       "slug":"sample","post_id":123,"approved":True,
       "job":"edit-sample", "editorial_sha": JOB_SHA}
REC = {"id":123, "status":"draft", "snapshot":"c"*64}
JOURNAL = {"status":"verified", "id":123,"job_sha":JOB_SHA,
           "job":{"id":"edit-sample","action":"edit_draft","approved":True,
                  "slug":"sample","post_id":123},
           "after":{"post_name":"sample","post_status":"draft","post_title":"Sample",
                    "post_content":"<p>Reviewed draft</p>", "featured":456}}
class TestReview(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        (self.root/"editorial").mkdir()
        self.file=self.root/(SHA+".json")
        self.file.write_text(json.dumps(REC))
        self.journal=self.root/"editorial/edit-sample.json"
        self.journal.write_text(json.dumps(JOURNAL))
        self.site=SimpleNamespace(name="trunkroom",domain="trunkroom-navi.click",state=self.root,
                                  settings={"publish_enabled":False},require_sheet=Mock(),
                                  wordpress=Mock(return_value={"id":123,"status":"draft","snapshot":"d"*64}))
    def tearDown(self): self.temp.cleanup()
    def test_valid(self):
        validate(JOB)
        refresh_verified_editorial_receipt(self.site,JOB,REC,self.file)
        self.assertEqual(json.loads(self.file.read_text())["snapshot"],"d"*64)
        self.assertEqual(self.site.wordpress.call_args.args[0],"reviewed_snapshot")
        self.assertEqual(self.site.wordpress.call_args.args[1]["reviewed"]["featured"],456)
    def test_validation(self):
        for changed in ({"approved":False},{"site":"minna"},{"editorial_sha":"bad"},{"job":"bad"},{"post_id":True}):
            with self.assertRaises(ValueError): validate({**JOB,**changed})
    def test_wrong_journal(self):
        for changed in ({"job_sha":"c"*64},{"status":"pending"},{"id":124},{"after":{**JOURNAL["after"], "post_status":"publish"}},{"after":{**JOURNAL["after"], "featured":0}}):
            self.journal.write_text(json.dumps({**JOURNAL,**changed}))
            with self.assertRaises(ValueError): refresh_verified_editorial_receipt(self.site,JOB,REC,self.file)
        self.site.wordpress.assert_not_called()
        self.assertEqual(json.loads(self.file.read_text()),REC)
    def test_live_mismatch(self):
        self.site.wordpress.side_effect=ValueError("reviewed_draft_changed")
        with self.assertRaises(ValueError): refresh_verified_editorial_receipt(self.site,JOB,REC,self.file)
        self.assertEqual(json.loads(self.file.read_text()),REC)
    def test_read_only_audit(self):
        job={"id":"now-audit", "site":"trunkroom","attempt":1,"operation":"audit_draft","post_id":123}
        validate(job)
        with self.assertRaises(ValueError): validate({**job,"site":"minna"})
        self.site.wordpress.return_value={"id":123,"status":"draft","image_count":4,"slug":"sample"}
        result=package_operation(self.site,job)
        self.assertEqual(json.loads(result["audit"])["image_count"],4)
        self.site.wordpress.assert_called_once_with("draft_audit", {"id":123,"domain":"trunkroom-navi.click"})
        self.assertEqual(json.loads(self.file.read_text()),REC)
    def test_publish_uses_existing_gate(self):
        def publish(sha, **kwargs):
            self.assertEqual(json.loads(self.file.read_text())["snapshot"],"d"*64)
            self.assertEqual(kwargs,{"expected_slug":"sample","approved_post_id":123})
            self.file.write_text(json.dumps({"id":123,"status":"publish","snapshot":"d"*64}))
        self.site.publish_final=Mock(side_effect=publish)
        self.site.wordpress.side_effect=[{"id":123,"status":"draft","snapshot":"d"*64},
                                         {"id":123,"status":"publish","url":"https://trunkroom-navi.click/sample/"}]
        with patch("dispatch.verify_public") as check:
            result=package_operation(self.site,JOB)
        self.assertEqual(result["status"],"publish")
        check.assert_called_once()
if __name__=="__main__": unittest.main()

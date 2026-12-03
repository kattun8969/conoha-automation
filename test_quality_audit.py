import unittest
from unittest.mock import Mock
from site_runtime import Site

class QualityAuditTests(unittest.TestCase):
    def setUp(self):
        self.site = Site.__new__(Site)
        self.site.domain = "mynewgear.cyou"
        self.site.require_sheet = Mock()
        self.site.store_row = Mock()
        self.site.wordpress = Mock(return_value={"id": 1435, "status": "draft",
            "snapshot": "a" * 64, "image_count": 1, "thumbnail_file_ok": True})

    def test_audit_read_only_route_and_receipt(self):
        self.assertEqual(self.site.audit(1435)["image_count"], 1)
        self.site.wordpress.assert_called_once_with("audit", {"id": 1435, "domain": self.site.domain})
        self.assertEqual(self.site.store_row.call_args.args[0], "audit:1435")

    def test_invalid_id_does_not_call_wordpress(self):
        for value in (0, -1, True, "1435"):
            with self.assertRaises(ValueError):
                self.site.audit(value)
        self.site.wordpress.assert_not_called()

    def test_reject_wrong_post_receipt(self):
        self.site.wordpress.return_value["id"] = 451
        with self.assertRaises(ValueError):
            self.site.audit(1435)
        self.site.store_row.assert_not_called()

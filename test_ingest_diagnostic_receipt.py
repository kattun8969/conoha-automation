import unittest
from ingest_diagnostic_receipt import receipt

class ReceiptTests(unittest.TestCase):
    def test_empty_not_success(self):
        self.assertEqual(receipt({"checked_utc":"test"})["status"], "no_classified_evidence")
    def test_error_mapping(self):
        r = receipt({"checked_utc":"test","activity":[{"events":[{"error_code":"authentication","retryable":True,"secret":"EXAMPLE_SECRET"},{"error_code":"transient_network"}]}]})
        self.assertFalse(r["events"][0]["retryable"])
        self.assertTrue(r["events"][1]["retryable"])
        self.assertNotIn("EXAMPLE_SECRET", str(r))
    def test_unknown(self):
        r = receipt({"checked_utc":"test","activity":[{"events":[{"error_code":"unknown"}]}]})
        self.assertEqual(r["events"], [])

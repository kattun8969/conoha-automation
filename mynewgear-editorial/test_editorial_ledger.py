import unittest
import json
from editorial_ledger import rows_from_log

class LedgerTests(unittest.TestCase):
    def test_dedupe(self):
        base = {"job":"test-v1","time":"2026-12-05T06:00:00+00:00","status":"verified","post_id":123,"wp_status":"publish"}
        later = dict(base, status="already_verified", time="2026-12-05T06:30:00+00:00")
        rows = rows_from_log(map(json.dumps,[base,later]))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][1],"完了")
        self.assertEqual(rows[0][3],1)
        self.assertEqual(rows[0][5],123)
    def test_invalid(self):
        self.assertEqual(rows_from_log(["bad",json.dumps({"job":"=formula","status":"verified","time":"2026-12-05T06:00:00+00:00"})]),[])
    def test_error(self):
        row = rows_from_log([json.dumps({"job":"test-v2","status":"error","time":"2026-12-05T06:00:00+00:00","reason":"existing_links_would_be_lost"})])[0]
        self.assertEqual(row[1],"エラー")
        self.assertEqual(row[9],"existing_links_would_be_lost")
        self.assertEqual(row[6],"")
if __name__ == "__main__":
    unittest.main()

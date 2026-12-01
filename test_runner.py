import tempfile
import unittest
import json
import sys
from pathlib import Path
from runner import run

class RunnerTests(unittest.TestCase):
    def test_modes_and_execution(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            common=root/"common"
            for site in ("a","b"):
                (root/site/"config").mkdir(parents=True)
                (root/site/"app").mkdir()
            a=root/"a/config/local.json"
            b=root/"b/config/local.json"
            a.write_text(json.dumps({"mode":"off"}))
            b.write_text(json.dumps({"mode":"active","jobs":{"produce":[sys.executable,"-c","print('ok')"]}}))
            self.assertEqual(run(a,"produce",False,common),"disabled")
            self.assertEqual(run(b,"produce",True,common),"preview")
            self.assertEqual(run(b,"produce",False,common),"success")
            self.assertTrue(list((root/"b/logs").glob("runner-*.log")))
            self.assertFalse((root/"a/logs").exists())
    def test_reject_escape(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"config").mkdir()
            p=root/"config/local.json"
            p.write_text(json.dumps({"mode":"active","working_directory":"..","jobs":{"produce":[sys.executable]}}))
            with self.assertRaises(ValueError):
                run(p,"produce")
if __name__=="__main__":
    unittest.main()

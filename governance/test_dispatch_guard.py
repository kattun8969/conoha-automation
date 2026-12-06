import json
import unittest
from dispatch_guard import permitted, require_permission

class GuardTests(unittest.TestCase):
    def setUp(self):
        self.item = {"repo":"mynewgear","issue":3,"dispatch_enabled":True,"status":"ready"}
        self.q = {"execution_enabled":True,"items":[self.item]}
    def check(self):
        return permitted(json.dumps(self.q),"mynewgear",3)
    def test_ready(self):
        self.assertTrue(self.check())
    def test_global_hold(self):
        self.q["execution_enabled"]=False
        self.assertFalse(self.check())
    def test_item_hold(self):
        self.item["dispatch_enabled"]=False
        self.assertFalse(self.check())
    def test_states(self):
        for state in ("migration_hold","merged_reference","cancelled","running","done","blocked"):
            self.item["status"]=state
            self.assertFalse(self.check())
    def test_duplicate(self):
        self.q["items"].append(dict(self.item))
        self.assertFalse(self.check())
    def test_wrong_target(self):
        self.assertFalse(permitted(json.dumps(self.q),"other",3))
        self.assertFalse(permitted(json.dumps(self.q),"mynewgear",4))
    def test_invalid(self):
        for raw in ("", "{", "null", "[]", '{"execution_enabled":true,"items":null}'):
            self.assertFalse(permitted(raw,"mynewgear",3))
    def test_strict_flags(self):
        self.q["execution_enabled"]=1
        self.assertFalse(self.check())
    def test_denial(self):
        with self.assertRaises(PermissionError):
            require_permission("{}","mynewgear",3)

if __name__ == "__main__":
    unittest.main()

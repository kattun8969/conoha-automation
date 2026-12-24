#!/usr/bin/env python3
"""Validate actual production dispatch schema without importing external connectors."""
import ast
import re
import unittest
from pathlib import Path

source=(Path(__file__).resolve().parent.parent / "dispatch.py").read_text()
tree=ast.parse(source)
names={"SHA", "OPS", "COMMON", "matches", "validate"}
selected=[]
for n in tree.body:
    if isinstance(n, ast.FunctionDef) and n.name in names:
        selected.append(n)
    elif isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id in names for x in n.targets):
        selected.append(n)
ns={"re":re,"SLUG":r"[a-z0-9]+(?:-[a-z0-9]+)*"}
exec(compile(ast.Module(body=selected,type_ignores=[]),"<dispatcher-schema>","exec"),ns)

class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.job={"id":"now-gpt-pochipp-diagnose-ge-7-20261225-0800","site":"mynewgear",
                  "operation":"pochipp_diagnose","attempt":1}
    def test_exact(self):
        ns["validate"](self.job)
        self.assertEqual(ns["OPS"][self.job["operation"]],set())
    def test_wrong_site(self):
        with self.assertRaises(ValueError): ns["validate"]({**self.job,"site":"trunkroom"})
    def test_no_arbitrary_url(self):
        with self.assertRaises(ValueError): ns["validate"]({**self.job,"product_url":"https://example.com/"})
    def test_no_arbitrary_query(self):
        with self.assertRaises(ValueError): ns["validate"]({**self.job,"query":"something else"})
    def test_no_approval_field(self):
        with self.assertRaises(ValueError): ns["validate"]({**self.job,"approved":True})
    def test_wrong_attempt(self):
        with self.assertRaises(ValueError): ns["validate"]({**self.job,"attempt":0})

if __name__=="__main__":unittest.main()

"""Release gate for the Minna news panel transformation (PHP required on ConoHa)."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent

class MinnaNewsTopTest(unittest.TestCase):
    def test_php_syntax_and_fixture(self):
        main = (ROOT / "mynewgear-editorial" / "mynewgear_editorial.php").read_text()
        helper = (ROOT / "mynewgear-editorial" / "minna-news-top.php").read_text()
        self.assertEqual(main.split("// BEGIN MINNA NEWS TOP HELPER\n", 1)[1].split("\n// END MINNA NEWS TOP HELPER", 1)[0], helper.removeprefix("<?php\n").rstrip())
        for file in ("mynewgear_editorial.php", "minna-news-top.php"):
            subprocess.run(["php", "-l", str(ROOT / "mynewgear-editorial" / file)], check=True)
        subprocess.run(["php", str(ROOT / "mynewgear-editorial" / "test-minna-news-top.php")], check=True)

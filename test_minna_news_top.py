"""Release gate for the Minna news panel transformation (PHP required on ConoHa)."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent

class MinnaNewsTopTest(unittest.TestCase):
    def test_php_syntax_and_fixture(self):
        for file in ("mynewgear_editorial.php", "minna-news-top.php"):
            subprocess.run(["php", "-l", str(ROOT / "mynewgear-editorial" / file)], check=True)
        subprocess.run(["php", str(ROOT / "mynewgear-editorial" / "test-minna-news-top.php")], check=True)

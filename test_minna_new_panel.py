"""Release gate for only the approved Minna new-machine home panel."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent

class MinnaNewPanelTest(unittest.TestCase):
    def test_php_syntax_and_fixture(self):
        folder = ROOT / "mynewgear-editorial"
        for path in ("mynewgear_editorial.php", "test-minna-new-panel.php"):
            subprocess.run(["php", "-l", str(folder / path)], check=True)
        subprocess.run(["php", str(folder / "test-minna-new-panel.php")], check=True)

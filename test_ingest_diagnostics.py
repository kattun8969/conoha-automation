import unittest
import tempfile
from pathlib import Path
from mynewgear_ingest_probe import classify_error, probe

class DiagnosticTests(unittest.TestCase):
    def test_categories(self):
        cases = [
            ("GitHub HTTP 401", "authentication", False),
            ("GitHub HTTP 403", "permission_or_rate_limit", False),
            ("GitHub HTTP 404", "repository_or_ref", False),
            ("git fetch connection reset", "transient_network", True),
            ("GitHub invalid manifest", "package_validation", False),
            ('{"github_errors":1}', "unclassified_github_error", False),
        ]
        for line, code, retryable in cases:
            with self.subTest(code=code):
                self.assertEqual(classify_error(line), {"error_code": code, "retryable": retryable})

    def test_rate_limit_and_success(self):
        self.assertEqual(classify_error("GitHub HTTP 429"), {"error_code": "rate_limit", "retryable": False})
        self.assertIsNone(classify_error("GitHub checksum verified"))
        self.assertIsNone(classify_error("GitHub fetched 401 files successfully"))

    def test_log_integration(self):
        with tempfile.TemporaryDirectory() as home:
            logs = Path(home) / "mynewgear-system" / "logs"
            logs.mkdir(parents=True)
            (logs / "ingest.log").write_text("GitHub HTTP 401 token=EXAMPLE_SECRET\n", encoding="utf-8")
            result = probe(home)
            self.assertEqual(result["activity"][0]["events"][0]["error_code"], "authentication")
            self.assertNotIn("EXAMPLE_SECRET", str(result))

    def test_no_secret_echo(self):
        result = classify_error("GitHub HTTP 401 token=EXAMPLE_SECRET")
        self.assertNotIn("EXAMPLE_SECRET", str(result))

    def test_unrelated(self):
        self.assertIsNone(classify_error("WordPress HTTP 401"))
        self.assertIsNone(classify_error('{"github_errors":0}'))

if __name__ == "__main__":
    unittest.main()

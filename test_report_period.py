from datetime import date
import unittest

from report_period import report_period


class ReportPeriodTests(unittest.TestCase):
    def test_same_cutoff_preserves_distinct_rows(self):
        cutoff = date(2026, 11, 30)
        cases = {
            "rolling": ("metrics:2026-11-30", "2026-11-03", "2026-11-30"),
            "weekly": ("metrics:weekly:2026-11-23:2026-11-29", "2026-11-23", "2026-11-29"),
            "monthly": ("metrics:monthly:2026-11-01:2026-11-30", "2026-11-01", "2026-11-30"),
        }
        for period, expected in cases.items():
            with self.subTest(period=period):
                self.assertEqual(report_period(period, None, None, cutoff), expected)

    def test_calendar_boundary_and_invalid_custom_dates(self):
        cutoff = date(2026, 1, 3)
        self.assertEqual(report_period("monthly", None, None, cutoff)[1:], ("2025-12-01", "2025-12-31"))
        self.assertEqual(report_period("custom", "2025-11-01", "2026-01-02", cutoff)[1:],
                         ("2025-11-01", "2026-01-02"))
        with self.assertRaisesRegex(ValueError, "report_dates_outside_final_window"):
            report_period("custom", "2026-01-03", "2026-01-04", cutoff)
        with self.assertRaisesRegex(ValueError, "invalid_report_date"):
            report_period("custom", "20260103", "2026-01-03", cutoff)

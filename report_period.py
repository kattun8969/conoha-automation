"""Select inclusive site reporting dates without mixing rows of different lengths."""

from datetime import date, timedelta


def report_period(period, start, end, cutoff):
    if period == "rolling":
        first, last = cutoff - timedelta(days=27), cutoff
    elif period == "weekly":
        # Latest complete Monday–Sunday window ending on or before the cutoff.
        last = cutoff - timedelta(days=(cutoff.weekday() + 1) % 7)
        first = last - timedelta(days=6)
    elif period == "monthly":
        last = cutoff.replace(day=1) - timedelta(days=1)
        if (cutoff + timedelta(days=1)).day == 1:
            last = cutoff
        first = last.replace(day=1)
    elif period == "custom":
        try:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid_report_date") from exc
        if (first.isoformat(), last.isoformat()) != (start, end):
            raise ValueError("invalid_report_date")
        if first > last or last > cutoff:
            raise ValueError("report_dates_outside_final_window")
    else:
        raise ValueError("invalid_report_period")

    start, end = first.isoformat(), last.isoformat()
    reference = f"metrics:{end}" if period == "rolling" else f"metrics:{period}:{start}:{end}"
    return reference, start, end

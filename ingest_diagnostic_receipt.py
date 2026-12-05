"""Read-only diagnostic receipt and recovery recommendations.
No retries or writes to WordPress are performed by this module.
"""
import json
from mynewgear_ingest_probe import probe

ACTIONS = {
    "authentication": "check_token",
    "rate_limit": "wait_for_reset",
    "permission_or_rate_limit": "check_permission_and_rate_limit",
    "repository_or_ref": "check_repository_and_branch",
    "transient_network": "bounded_read_retry",
    "package_validation": "isolate_and_validate_package",
    "unclassified_github_error": "inspect_private_execution_log",
}

def receipt(snapshot):
    events = []
    for group in snapshot.get("activity", []):
        for event in group.get("events", []):
            code = event.get("error_code")
            if code not in ACTIONS:
                continue
            events.append({
                "error_code": code,
                "retryable": code == "transient_network",
                "next_action": ACTIONS[code],
                "time": event.get("time"),
            })
    return {
        "schema": 1,
        "site": "mynewgear",
        "checked_utc": snapshot["checked_utc"],
        "status": "historical_error_evidence" if events else "no_classified_evidence",
        "events": events,
        "logs_seen": snapshot.get("log_files_seen", 0),
    }

if __name__ == "__main__":
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", default=str(Path.home()))
    args = parser.parse_args()
    print(json.dumps(receipt(probe(args.home)), ensure_ascii=False))

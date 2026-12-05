#!/usr/bin/env python3
"""Read-only diagnostic for ConoHa mynewgear cron ingest activity.

No credentials or raw cron/log lines are printed.
"""
import datetime as dt
import json
from pathlib import Path
import re
import argparse
import os

TASK_RE = re.compile(r"\b(ingest|intake|publish|produce|update|report|check)\b", re.I)
EXIT_RE = re.compile(r"\bexit\s*=\s*(-?\d+)\b", re.I)
TIME_RE = re.compile(r"^\s*(\d{4}-\d{2}-\d{2}[T ][0-9:]+)")
SAFE = re.compile(r"^[a-zA-Z0-9_.-]+$")
LOG_LIMIT = 150000
SCAN_LIMIT = 24


def classify_error(line):
    """Return only fixed diagnostic labels; never expose log text or secrets."""
    if not re.search(r"github|git fetch|git pull|git clone|git ls-remote", line, re.I):
        return None
    patterns = (
        (r"(?:HTTP(?:Error)?[ :]+|status(?:_code)?[ =:]+)401\b|bad credentials|authentication failed", "authentication", False),
        (r"(?:HTTP(?:Error)?[ :]+|status(?:_code)?[ =:]+)429\b", "rate_limit", False),
        (r"(?:HTTP(?:Error)?[ :]+|status(?:_code)?[ =:]+)403\b|permission denied|rate limit", "permission_or_rate_limit", False),
        (r"(?:HTTP(?:Error)?[ :]+|status(?:_code)?[ =:]+)404\b|repository not found|remote ref.*not found", "repository_or_ref", False),
        (r"(?:HTTP(?:Error)?[ :]+|status(?:_code)?[ =:]+)50[234]\b|timed out|connection reset|could not resolve", "transient_network", True),
        (r"(?:sha256|checksum|hash) mismatch|invalid manifest", "package_validation", False),
        (r"github_errors[\x22\x27]?\s*:\s*[1-9]\d*", "unclassified_github_error", False),
    )
    for pattern, code, retryable in patterns:
        if re.search(pattern, line, re.I):
            return {"error_code": code, "retryable": retryable}
    return None


def probe(home):
    home = Path(home).expanduser().resolve()
    site = home / "mynewgear-system"
    now = dt.datetime.now(dt.timezone.utc)
    out = {
        "checked_utc": now.isoformat(),
        "site_dir_exists": site.is_dir(),
        "app_file_names": [],
        "log_files_seen": 0,
        "activity": [],
        "unclassified_logs": 0,
        "note": "Names/status metadata only. This cannot certify publish without a matching WordPress ID and execution record."
    }
    app = site / "app"
    if app.is_dir():
        out["app_file_names"] = sorted(x.name for x in app.iterdir()
                                       if x.is_file() and SAFE.fullmatch(x.name)
                                       and x.suffix in (".py", ".sh"))[:50]
    logs = [site / "logs", home / "automation-common" / "logs"]
    files = []
    for d in logs:
        if d.is_dir():
            files.extend(p for p in d.iterdir() if p.is_file() and
                         p.suffix in (".log", ".jsonl", ".txt") and
                         SAFE.fullmatch(p.name) and p.stat().st_size <= 8_000_000)
    files.sort(key=lambda x: x.stat().st_mtime, reverse=True)
    for p in files[:SCAN_LIMIT]:
        out["log_files_seen"] += 1
        try:
            with p.open("rb") as handle:
                handle.seek(max(0, p.stat().st_size - LOG_LIMIT))
                raw = handle.read(LOG_LIMIT).decode("utf-8", "replace")
        except OSError:
            out["unclassified_logs"] += 1
            continue
        snippets = []
        for line in raw.splitlines():
            if "mynewgear" not in line.lower() and p.parent == logs[1]:
                continue
            # Never include raw log text. Extract only whitelisted fields.
            kind = TASK_RE.search(line)
            ex = EXIT_RE.search(line)
            processed = re.search(r'["\']processed["\']\s*:\s*(\d+)', line)
            draft_count = re.search(r'["\']draft_ids["\']\s*:\s*\[([^\]]{0,180})\]', line)
            status = re.search(r'["\']status["\']\s*:\s*["\'](success|error|failed|ok|draft|publish)["\']', line, re.I)
            diagnostic = classify_error(line)
            if not any((kind, ex, processed, status, diagnostic)):
                continue
            t = TIME_RE.search(line)
            item = {}
            if diagnostic:
                item.update(diagnostic)
            if t:
                item["time"] = t.group(1)
            if kind:
                item["task"] = kind.group(1).lower()
            if ex:
                item["exit"] = int(ex.group(1))
            if processed:
                item["processed"] = int(processed.group(1))
            if draft_count:
                ids = re.findall(r"\d{1,9}", draft_count.group(1))
                item["draft_ids"] = [int(x) for x in ids[:12]]
            if status:
                item["status"] = status.group(1).lower()
            if item:
                snippets.append(item)
        if snippets:
            out["activity"].append({
                "file_group": "site" if p.parent == logs[0] else "common",
                "log_name": p.name,
                "events": snippets[-12:]
            })
    out["activity"] = out["activity"][:10]
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", default=str(Path.home()))
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(probe(args.home), indent=2, ensure_ascii=False))

"""Export editorial execution log to the existing work ledger.
Dry run by default. Single writer; never invokes WordPress.
"""
import argparse
import json
import re
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections import Counter

HEADER = ["work_id","status","last_attempt_jst","attempts","source","wp_id","wp_status","image_count","result","error","revision","updated_jst"]
STATUS = {"verified":"完了","already_verified":"完了","ready":"検証待ち","error":"エラー","restored":"エラー","verification_failed_restored":"エラー","recovery_required":"ユーザー操作待ち"}
SITES = ("mynewgear", "trunkroom", "minna")
TAB = "ConoHa work mynewgear"
BOOK = "1u2wU8w3dvYa5t5uEXSP8X3Z-Yc6tHKDxkbRDdhHsbEw"

def rows_from_log(lines, site="mynewgear"):
    latest, counts = {}, Counter()
    for line in lines:
        try:
            e = json.loads(line)
            if e.get("site", "mynewgear") != site:
                continue
            job = e["job"]
            status = e["status"]
            if not re.fullmatch(r"[a-z0-9-]{1,90}", job) or status not in STATUS:
                continue
            stamp = datetime.fromisoformat(e["time"])
            if stamp.tzinfo is None:
                continue
            stamp = stamp.astimezone(timezone(timedelta(hours=9))).isoformat()
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        previous = latest.get(job)
        if status == "ready" and previous and previous[8] != "ready":
            continue
        attempts = e.get("attempts")
        if type(attempts) is int and attempts > 0:
            counts[job] = max(attempts, counts[job])
        elif status not in ("already_verified", "ready"):
            counts[job] += 1
        if previous and stamp < previous[2]:
            continue
        reason = e.get("reason", "")
        if not isinstance(reason, str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,100}", reason):
            reason = ""
        pid = e.get("post_id", "")
        pid = pid if type(pid) is int and pid > 0 else ""
        wp = e.get("wp_status", "")
        wp = wp if wp in ("publish","draft") else ""
        if status == "already_verified" and not wp:
            wp = previous[6] if previous else ""
        images = e.get("image_count", e.get("body_images", ""))
        images = images if type(images) is int and images >= 0 else ""
        if previous and status == "already_verified":
            pid = pid or previous[5]
            images = previous[7] if images == "" else images
        revision = e.get("revision") or ""
        if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
            revision = ""
        next_action = e.get("next")
        detail = f"{status}: {next_action}" if next_action in ("review_job", "register_new_job_id") else status
        if status in ("verified", "already_verified"):
            featured = e.get("featured_image")
            links = e.get("added_links")
            if type(featured) is int and type(links) is int:
                detail += f": featured={featured}; added_links={links}"
        latest[job] = [job, STATUS[status], stamp, "", "editorial", pid, wp, images, detail, reason, revision, stamp]
    for job, row in latest.items():
        row[3] = counts[job] or ""
    return list(latest.values())

def sync(service, rows, site="mynewgear"):
    tab = f"ConoHa work {site}"
    api = service.spreadsheets().values()
    existing = api.get(spreadsheetId=BOOK, range=f"'{tab}'!A1:L2000").execute().get("values", [])
    if len(existing) < 2 or existing[0] != [f"conoha-work:v1:{site}"] or existing[1] != HEADER:
        raise ValueError("ledger_header_mismatch")
    index = {}
    for i, row in enumerate(existing[2:], 3):
        if not row or not row[0]:
            continue
        if row[0] in index:
            raise ValueError("duplicate_work_id")
        index[row[0]] = (i, row)
    changes = []
    next_row = len(existing) + 1
    for row in rows:
        if row[0] in index:
            i, old = index[row[0]]
            old = (old + [""] * 12)[:12]
            if row[8] == "ready" and old[8] and old[8] != "ready":
                continue
            if old[2] and str(old[2]) > row[2]:
                continue
            for j in (5,6,7,10):
                if row[j] == "":
                    row[j] = old[j]
            if row[3] == "":
                row[3] = old[3]
            elif str(old[3]).isdigit():
                row[3] = max(int(old[3]), row[3])
            if row == old:
                continue
        else:
            i = next_row
            next_row += 1
        if i > 2000:
            raise ValueError("ledger_full")
        changes.append({"range":f"'{tab}'!A{i}:L{i}","values":[row]})
    if changes:
        api.batchUpdate(spreadsheetId=BOOK, body={"valueInputOption":"RAW","data":changes}).execute()
        ranges = [change["range"] for change in changes]
        actual = api.batchGet(spreadsheetId=BOOK, ranges=ranges, valueRenderOption="UNFORMATTED_VALUE").execute()
        expected = [change["values"][0] for change in changes]
        returned = [result.get("values", [[]])[0] for result in actual.get("valueRanges", [])]
        if len(returned) != len(expected) or any((got + [""] * 12)[:12] != wanted for got, wanted in zip(returned, expected)):
            raise ValueError("ledger_readback_mismatch")
    return len(changes)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--home", type=Path, default=Path.home())
    p.add_argument("--apply", action="store_true")
    p.add_argument("--site", choices=SITES, default="mynewgear")
    p.add_argument("--private-queue", action="store_true")
    args = p.parse_args()
    suffix = "-editorial-private.log" if args.private_queue else "-editorial.log"
    log = args.home / "automation-common/logs" / (args.site + suffix)
    with log.open(encoding="utf-8", errors="replace") as f:
        rows = rows_from_log(f, args.site)
    if not args.apply:
        print(json.dumps(rows, ensure_ascii=False))
        return
    import fcntl
    from google.oauth2.service_account import Credentials
    from googleapiclient.discovery import build
    cred = Credentials.from_service_account_file(str(args.home / (args.site + "-system/config/google-service-account.json")), scopes=["https://www.googleapis.com/auth/spreadsheets"])
    lock = args.home / "automation-common/locks/editorial-ledger.lock"
    shared = args.home / "automation-common/locks/jobs.lock"
    with shared.open("a") as jobs, lock.open("a") as f:
        fcntl.flock(jobs, fcntl.LOCK_EX)
        fcntl.flock(f, fcntl.LOCK_EX)
        service = build("sheets","v4",credentials=cred,cache_discovery=False)
        print(json.dumps({"updated":sync(service, rows, args.site)}))

if __name__ == "__main__":
    main()

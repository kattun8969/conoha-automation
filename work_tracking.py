"""Local work receipts mirrored to a per-site tab in the existing workbook."""
from datetime import datetime
from urllib.error import HTTPError
from zoneinfo import ZoneInfo
import json
import re

WORK_COLUMNS = ("work_id", "status", "last_attempt_jst", "attempts", "source",
                "wp_id", "wp_status", "image_count", "result", "error",
                "revision", "updated_jst")
STATUSES = ("未受付", "受付済み", "実行中", "一部完了", "エラー", "ユーザー操作待ち", "検証待ち", "完了")
WORK_ID = r"[a-z0-9][a-z0-9:-]{0,89}"


def now_jst():
    return datetime.now(ZoneInfo("Asia/Tokyo")).isoformat(timespec="seconds")


def error_code(error):
    if isinstance(error, HTTPError):
        return f"http_{error.code}"
    message = str(error)
    return message if re.fullmatch(r"[a-z][a-z_0-9]{0,95}", message) else type(error).__name__


class WorkTracker:
    def __init__(self, site, save):
        self.site = site
        self.save = save
        self.folder = site.state / "work"
        self.folder.mkdir(mode=0o700, exist_ok=True)
        self.tab = f"ConoHa work {site.name}"
        self.marker = f"conoha-work:v1:{site.name}"

    def load(self, key):
        if not re.fullmatch(WORK_ID, key):
            raise ValueError("invalid_work_id")
        path = self.folder / f"{key}.json"
        if path.exists():
            return json.loads(path.read_bytes())
        return {"work_id": key, "status": "未受付", "attempts": 0}

    def update(self, row, **fields):
        row.update(fields, updated_jst=now_jst(), synced=False)
        path = self.folder / f"{row['work_id']}.json"
        self.save(path, row)
        self.mirror(path, row)

    def mirror(self, path, row):
        try:
            self.site.store_row(row["work_id"], [row.get(field, "") for field in WORK_COLUMNS[1:]],
                                tab=self.tab, marker=self.marker, columns=WORK_COLUMNS)
        except Exception as error:
            print(json.dumps({"work_id": row["work_id"], "tracking_sync_error": error_code(error)}))
            return
        row["synced"] = True
        self.save(path, row)

    def flush(self):
        for path in sorted(self.folder.glob("*.json")):
            row = json.loads(path.read_bytes())
            if not row.get("synced"):
                self.mirror(path, row)
                if not row.get("synced"):
                    break

    def begin(self, key, revision, source, retry=False):
        row = self.load(key)
        same_revision = row.get("revision") == revision
        if same_revision and (row.get("wp_id") and row["status"] in ("検証待ち", "完了")
                              or row.get("revision_attempts", 0) >= 3 and not retry):
            return None
        attempts = row.get("revision_attempts", 0) if same_revision else 0
        self.update(row, status="実行中", last_attempt_jst=now_jst(), attempts=row["attempts"] + 1,
                    revision_attempts=attempts + (not retry), revision=revision, source=source,
                    wp_id="", wp_status="", image_count="", result="", error="")
        return row

    def receipt(self, row, receipt, status):
        if row.get("status") == "完了":
            status = "完了"
        self.update(row, status=status, wp_id=receipt["id"], wp_status=receipt["status"],
                    image_count=receipt.get("image_count", ""), result="wordpress_verified", error="")


def cron_health(values, now=None):
    now = now or datetime.fromisoformat(now_jst())
    times = {"ingest": 75 * 60, "report": 26 * 60 * 60}
    rows = {row[0]: row for row in values if row}
    health = {}
    for task, limit in times.items():
        row = rows.get(f"cron:{task}")
        if not row or len(row) < 3 or not row[2]:
            health[task] = "未観測"
            continue
        try:
            age = (now - datetime.fromisoformat(row[2])).total_seconds()
        except (ValueError, TypeError):
            health[task] = "日時異常"
            continue
        health[task] = "稼働途絶" if age > limit else "日時異常" if age < 0 else row[1]
    return health

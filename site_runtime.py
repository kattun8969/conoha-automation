"""ConoHa site jobs. Keep settings, inputs and state outside the checkout."""
import argparse
import csv
from datetime import date, datetime, timedelta
import fcntl
import hashlib
import json
from pathlib import Path
from secrets import randbelow
import re
import subprocess
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
import zipfile
from zoneinfo import ZoneInfo

from article_package import validate
from github_intake import GitHubInbox, PACKAGE_ID
from draft_images import KIND, validate_files, validate_manifest
from work_tracking import WorkTracker, WORK_COLUMNS, STATUSES, cron_health, error_code, now_jst

SITES = {
    "trunkroom": ("trunkroom-navi.click", "trunkroom-growth", "1eTPufzXXD1zWjr4DuKTjRmdYx9rzKiAg"),
    "mynewgear": ("mynewgear.cyou", "mynewgear", "1rQLOJwCscuVVQNzc6Ph7bqu2jQD4eCUN"),
    "minna": ("kajiplus.info", "slot-intelligence-demo", "1N1Cd5XJy7Xo0ZBMSHg_UPkd8KixwAXYY"),
}
MANAGEMENT = "1u2wU8w3dvYa5t5uEXSP8X3Z-Yc6tHKDxkbRDdhHsbEw"
DRIVE = "https://www.googleapis.com/drive/v3"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
GSC = "https://searchconsole.googleapis.com/webmasters/v3/sites"
GA4 = "https://analyticsdata.googleapis.com/v1beta/properties"
SCOPES = {
    "drive": "https://www.googleapis.com/auth/drive.readonly",
    "sheets": "https://www.googleapis.com/auth/spreadsheets",
    "gsc": "https://www.googleapis.com/auth/webmasters.readonly",
    "ga4": "https://www.googleapis.com/auth/analytics.readonly",
}
REPORT_COLUMNS = ("reference", "status", "wp_id", "from", "through", "clicks", "impressions",
                  "sessions", "ga4_revenue", "ga4_currency", "confirmed_revenue_jpy", "cost_jpy")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(value, f, ensure_ascii=False)
            f.flush()
            import os
            os.fsync(f.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def request(url, method="GET", payload=None, headers=None, binary=False, max_bytes=8_000_000):
    headers = dict(headers or {})
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    with urlopen(Request(url, data=data, headers=headers, method=method), timeout=35) as response:
        value = response.read(max_bytes + 1)
    if len(value) > max_bytes:
        raise ValueError("response_too_large")
    return value if binary else json.loads(value)


def unpack(data, target):
    import io
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        names = [m.filename for m in members]
        if (len(names) != len(set(names)) or len(names) > 14
                or "article.json" not in names
                or any(not re.fullmatch(r"(?:article\.(?:html|json)|[a-zA-Z0-9_-]+\.webp)", m.filename)
                       or m.file_size > 500_000 or m.is_dir() for m in members)):
            raise ValueError("invalid_zip_entries")
        if archive.getinfo("article.json").file_size > 65_536:
            raise ValueError("manifest_too_large")
        doc = json.loads(archive.read("article.json"))
        if isinstance(doc, dict) and doc.get("kind") == KIND:
            if set(names) != validate_manifest(doc) | {"article.json"}:
                raise ValueError("invalid_image_zip_entries")
            for member in members:
                (target / member.filename).write_bytes(archive.read(member))
            validate_files(doc, target)
            return doc
        if "article.html" not in names:
            raise ValueError("invalid_zip_entries")
        for member in members:
            (target / member.filename).write_bytes(archive.read(member))
    validate(target)
    assets = {asset["filename"] for asset in doc["assets"]}
    if not assets <= set(names) or set(names) != assets | {"article.json", "article.html"}:
        raise ValueError("invalid_zip_manifest")
    if doc.get("featured_image") and doc["featured_image"] not in assets:
        raise ValueError("unknown_featured_image")
    body = (target / "article.html").read_text(encoding="utf-8")
    refs = set(re.findall(r'asset://([a-zA-Z0-9_-]+\.webp)', body))
    if not refs <= assets or body.count("asset://") != len(re.findall(r'asset://[a-zA-Z0-9_-]+\.webp', body)):
        raise ValueError("invalid_asset_reference")
    return doc


class Site:
    def __init__(self, home, name):
        self.name = name
        self.home = home
        self.domain, self.repo, self.folder = SITES[name]
        self.root = home / (name + "-system")
        self.config = self.root / "config"
        self.settings = json.loads((self.config / "common-runtime.json").read_bytes())
        self.state = self.root / "common-runtime-state"
        self.state.mkdir(mode=0o700, exist_ok=True)
        self.tokens = {}

    def google(self, service, url, **kwargs):
        if service not in self.tokens:
            from google.auth.transport.requests import Request as GoogleRequest
            from google.oauth2.service_account import Credentials
            info = json.loads((self.config / "google-service-account.json").read_bytes())
            if info.get("token_uri") != "https://oauth2.googleapis.com/token":
                raise ValueError("unexpected_token_endpoint")
            cred = Credentials.from_service_account_info(info, scopes=[SCOPES[service]])
            cred.refresh(GoogleRequest())
            self.tokens[service] = cred.token
        return request(url, headers={"Authorization": "Bearer " + self.tokens[service]}, **kwargs)

    def sheets_values(self, tab, cells, values=None, workbook=MANAGEMENT):
        target = quote("'" + tab + "'!" + cells, safe="")
        url = f"{SHEETS}/{workbook}/values/{target}"
        if values is None:
            return self.google("sheets", url + "?valueRenderOption=UNFORMATTED_VALUE").get("values", [])
        return self.google("sheets", url + "?valueInputOption=RAW", method="PUT", payload={"values": values})

    @property
    def tab(self):
        return "ConoHa v1 " + self.name

    def init_sheet(self, *, tab=None, marker=None, columns=REPORT_COLUMNS):
        tab = tab or self.tab
        marker = marker or f"conoha-common:v1:{self.name}"
        # Only create a new tab. Existing tabs are verified by their ownership marker.
        metadata = self.google("sheets", f"{SHEETS}/{MANAGEMENT}?fields=sheets(properties(title))")
        if tab not in {item["properties"]["title"] for item in metadata.get("sheets", [])}:
            sheet_id = 1 + randbelow(2_000_000_000)
            headers = [[marker], columns]
            self.google("sheets", f"{SHEETS}/{MANAGEMENT}:batchUpdate", method="POST", payload={
                "requests": [
                    {"addSheet": {"properties": {"sheetId": sheet_id, "title": tab,
                        "gridProperties": {"rowCount": 2000, "columnCount": 12}}}},
                    {"updateCells": {"start": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 0},
                        "rows": [{"values": [{"userEnteredValue": {"stringValue": cell}} for cell in row]}
                                 for row in headers], "fields": "userEnteredValue"}},
                ]})
        if columns is REPORT_COLUMNS:
            self.require_sheet()
        else:
            self.require_sheet(tab, marker, columns)

    def require_sheet(self, tab=None, marker=None, columns=REPORT_COLUMNS):
        actual = self.sheets_values(tab or self.tab, "A1:L2")
        if actual != [[marker or f"conoha-common:v1:{self.name}"], list(columns)]:
            raise ValueError("sheet_ownership_mismatch")

    def store_row(self, key, values, *, tab=None, marker=None, columns=REPORT_COLUMNS):
        if tab is None:
            self.require_sheet()
            tab = self.tab
        else:
            self.require_sheet(tab, marker, columns)
        rows = self.sheets_values(tab, "A3:A2000")
        matching = [3 + i for i, row in enumerate(rows) if row == [key]]
        if len(matching) > 1:
            raise ValueError("duplicate_sheet_reference")
        number = matching[0] if matching else 3 + len(rows)
        if number > 2000:
            raise ValueError("sheet_full")
        cells = f"A{number}:L{number}"
        self.sheets_values(tab, cells, [[key, *values, *[""] * (11 - len(values))]])
        readback = self.sheets_values(tab, cells)
        expected = [key, *values]
        while expected[-1] == "":
            expected.pop()
        if len(readback) != 1 or readback[0] != expected:
            raise ValueError("sheet_readback_mismatch")

    def drive_files(self):
        page = None
        for _ in range(100):
            args = {"q": f"'{self.folder}' in parents and trashed=false",
                    "fields": "nextPageToken,incompleteSearch,files(id,name,size,sha256Checksum)",
                    "pageSize": 100, "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
            if page:
                args["pageToken"] = page
            data = self.google("drive", f"{DRIVE}/files?{urlencode(args)}")
            if data.get("incompleteSearch"):
                raise ValueError("drive_incomplete_search")
            yield from data.get("files", [])
            page = data.get("nextPageToken")
            if not page:
                return
        raise ValueError("drive_page_limit")

    def wordpress(self, verb, payload):
        path = (self.home / "public_html" / self.domain).resolve()
        if path.parent != (self.home / "public_html").resolve() or not (path / "wp-config.php").is_file():
            raise ValueError("wordpress_path")
        phar = self.home / "automation-common" / "bin" / "wp-cli.phar"
        with tempfile.TemporaryDirectory(dir=self.state) as tmp:
            input_file = Path(tmp) / "request.json"
            input_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            user = self.settings.get("wp_user_id")
            options = []
            if verb != "check":
                if type(user) is not int or user < 1:
                    raise ValueError("invalid_wp_user_id")
                options = [f"--user={user}"]
            cmd = ["php", str(phar), "--path=" + str(path), *options, "eval-file",
                   str(Path(__file__).with_name("wordpress_job.php")), verb, str(input_file)]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=150)
        if result.returncode:
            match = re.search(r"^Error: ([a-z_]+)\s*$", result.stderr, re.MULTILINE)
            if match:
                raise RuntimeError(match[1])
        output = [line[8:] for line in result.stdout.splitlines() if line.startswith("CONOHA: ")]
        if result.returncode or len(output) != 1:
            raise RuntimeError("wordpress_result_unconfirmed")
        return json.loads(output[0])

    def ingest_package(self, data, sha):
        with tempfile.TemporaryDirectory(dir=self.state) as tmp:
            doc = unpack(data, Path(tmp))
            if doc.get("site") != self.name:
                raise ValueError("package_site_mismatch")
            images_only = doc.get("kind") == KIND
            if images_only and self.settings.get("draft_images_enabled") is not True:
                raise ValueError("draft_images_disabled")
            if images_only and (self.state / f"{sha}.json").is_file():
                return None
            result = self.wordpress("draft-images" if images_only else "draft",
                                    {"directory": tmp, "sha": sha, "domain": self.domain})
            if images_only:
                if (doc.get("post_id", result.get("id")) != result.get("id")
                        or set(result.get("images", {})) != {asset["filename"] for asset in doc["assets"]}):
                    raise ValueError("invalid_wordpress_image_receipt")
                result["kind"] = KIND
        if result.get("status") != "draft" or type(result.get("id")) is not int or result["id"] < 1:
            raise ValueError("invalid_wordpress_draft_receipt")
        result["image_count"] = len(doc["assets"])
        self.store_row(sha, [result["status"], result["id"]])
        atomic_json(self.state / f"{sha}.json", result)
        return result["id"]

    def tracked_ingest(self, key, revision, source, fetch):
        tracker = getattr(self, "tracker", None)
        row = tracker.begin(key, revision, source, retry=self.retry_work) if tracker else None
        if tracker and row is None:
            return None
        try:
            data, sha = fetch()
            receipt_path = self.state / f"{sha}.json"
            post_id = None
            if not receipt_path.is_file() or tracker is None:
                post_id = self.ingest_package(data, sha)
            if tracker:
                tracker.receipt(row, json.loads(receipt_path.read_bytes()), "検証待ち")
            return post_id
        except Exception as error:
            if tracker:
                tracker.update(row, status="エラー", result="retry_limit" if row["revision_attempts"] >= 3 else "failed",
                               error=error_code(error))
            raise

    def ingest_drive(self, limit, expected_sha):
        pending = {}
        errors = []
        tracker = getattr(self, "tracker", None)
        found = False
        for item in self.drive_files():
            if not item["name"].endswith(".ready.zip"):
                continue
            sha = item.get("sha256Checksum", "")
            if expected_sha is not None and sha != expected_sha:
                continue
            size = str(item.get("size", ""))
            if not re.fullmatch(r"[a-f0-9]{64}", sha) or not re.fullmatch(r"[0-9]{1,7}", size) or not 0 < int(size) <= 7_000_000:
                if not tracker:
                    raise ValueError("drive_package_metadata")
                errors.append({"error": "drive_package_metadata"})
                continue
            found = True
            if tracker and tracker.load(sha).get("revision_attempts", 0) >= 3 and not self.retry_work:
                continue
            if (expected_sha is not None and not tracker) or not (self.state / f"{sha}.json").is_file():
                pending[sha] = item["id"]
        if expected_sha is not None and not found:
            raise ValueError("expected_drive_package_missing")
        receipts = []
        for sha, file_id in list(pending.items())[:max(limit, 5) if tracker else limit]:
            if len(receipts) >= limit:
                break

            def fetch():
                data = self.google("drive", f"{DRIVE}/files/{quote(file_id, safe='')}?alt=media&supportsAllDrives=true",
                                   binary=True, max_bytes=7_000_000)
                if digest(data) != sha:
                    raise ValueError("drive_package_changed")
                return data, sha

            try:
                post_id = self.tracked_ingest(sha, sha, "drive", fetch)
                if post_id is not None:
                    receipts.append(post_id)
            except Exception as error:
                if not tracker:
                    raise
                errors.append({"id": sha, "error": error_code(error)})
        if tracker:
            self.drive_errors = errors
        return receipts

    def github_intake_enabled(self):
        return (self.name == "trunkroom" or "github_intake_repository" in self.settings) and (
            self.config / "github-intake.token").exists()

    def github_inbox(self):
        token_file = self.config / "github-intake.token"
        if self.name == "trunkroom":
            return GitHubInbox(token_file)
        return GitHubInbox(token_file, self.settings["github_intake_repository"],
                           f"{self.name}-intake", verify_private=True)

    def ingest_github(self, limit, target):
        inbox = self.github_inbox()
        packages = inbox.packages()
        if target is not None:
            if target not in packages:
                raise ValueError("expected_github_package_missing")
            packages = {target: packages[target]}

        receipts, errors = [], []
        attempts = 0
        for name, files in packages.items():
            revision = inbox.fingerprint(files)
            marker = self.state / f"github-{revision}.json"
            if marker.is_file():
                continue
            if len(receipts) >= limit or attempts >= max(5, limit):
                break
            tracker = getattr(self, "tracker", None)
            if tracker:
                row = tracker.load(name)
                if row.get("revision") == revision and row.get("revision_attempts", 0) >= 3 and not self.retry_work:
                    continue
            attempts += 1
            try:
                if tracker:
                    def fetch():
                        package = inbox.ready_zip(files)
                        return package, digest(package)
                    post_id = self.tracked_ingest(name, revision, "github", fetch)
                    if post_id is not None:
                        receipts.append(post_id)
                    continue
                package = inbox.ready_zip(files)
                sha = digest(package)
                if not (self.state / f"{sha}.json").is_file():
                    post_id = self.ingest_package(package, sha)
                    if post_id is not None:
                        receipts.append(post_id)
                atomic_json(marker, {"package_sha": sha})
            except Exception as error:
                if tracker:
                    errors.append({"id": name, "error": error_code(error)})
                    continue
                if not isinstance(error, (ValueError, KeyError, TypeError, RuntimeError)):
                    raise
                # Record only the exception type and package ID. The article and
                # response body can contain private inputs.
                errors.append({"id": name, "error": type(error).__name__})
                if isinstance(error, RuntimeError) and error.args == ("slug_conflict",):
                    errors[-1]["error"] = "slug_conflict"
        return receipts, errors

    def ingest(self, expected_sha=None, github_inbox_id=None):
        self.require_sheet()
        limit = self.settings.get("batch_limit", 3)
        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError("invalid_batch_limit")
        if expected_sha is not None and not re.fullmatch(r"[a-f0-9]{64}", expected_sha):
            raise ValueError("invalid_expected_package")
        if github_inbox_id is not None and (
                expected_sha is not None or len(github_inbox_id) > 90
                or not re.fullmatch(PACKAGE_ID, github_inbox_id) or not self.github_intake_enabled()):
            raise ValueError("invalid_or_disabled_github_intake")

        self.drive_errors = []
        tracker = getattr(self, "tracker", None)
        try:
            receipts = [] if github_inbox_id else self.ingest_drive(limit, expected_sha)
        except Exception as error:
            if not tracker or expected_sha:
                raise
            self.drive_errors = [{"error": error_code(error)}]
            receipts = []
        errors = []
        remaining = limit - len(receipts)
        if expected_sha is None and remaining and self.github_intake_enabled():
            try:
                github_receipts, errors = self.ingest_github(remaining, github_inbox_id)
                receipts.extend(github_receipts)
            except Exception as error:
                if not tracker or github_inbox_id:
                    raise
                errors = [{"error": error_code(error)}]
        result = {"processed": len(receipts), "draft_ids": receipts}
        if errors:
            result["github_errors"] = errors
        if getattr(self, "drive_errors", None):
            result["drive_errors"] = self.drive_errors
        return result

    def publish(self, sha):
        if not self.settings.get("publish_enabled") or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise ValueError("publish_not_enabled")
        self.require_sheet()
        receipt = json.loads((self.state / f"{sha}.json").read_bytes())
        if receipt.get("kind") == KIND:
            raise ValueError("image_package_not_publishable")
        result = self.wordpress("publish", {**receipt, "sha": sha, "domain": self.domain})
        if "image_count" in receipt:
            result["image_count"] = receipt["image_count"]
        self.store_row(sha, [result["status"], result["id"]])
        atomic_json(self.state / f"{sha}.json", result)
        if getattr(self, "tracker", None):
            for path in self.tracker.folder.glob("*.json"):
                row = self.tracker.load(path.stem)
                if row.get("wp_id") == result["id"] and row.get("wp_status") == "draft":
                    self.tracker.receipt(row, result, "検証待ち")
        return {"published": 1}

    def gsc(self, start, end):
        prop = self.settings["gsc_property"]
        if prop not in {f"sc-domain:{self.domain}", f"https://{self.domain}/"}:
            raise ValueError("gsc_site_mismatch")
        return self.google("gsc", f"{GSC}/{quote(prop, safe='')}/searchAnalytics/query", method="POST",
                           payload={"startDate": start, "endDate": end, "dataState": "final"}).get("rows", [])

    def ga4(self, start, end):
        prop = str(self.settings["ga4_property"])
        if not re.fullmatch(r"[0-9]+", prop):
            raise ValueError("invalid_ga4_property")
        response = self.google("ga4", f"{GA4}/{prop}:runReport", method="POST", payload={
            "dateRanges": [{"startDate": start, "endDate": end}],
            "metrics": [{"name": "sessions"}, {"name": "totalRevenue"}],
            "dimensionFilter": {"filter": {"fieldName": "hostName", "stringFilter": {
                "matchType": "EXACT", "value": self.domain}}},
        })
        rows = response.get("rows", [])
        return ([item["value"] for item in rows[0]["metricValues"]] if rows else ["", ""],
                response.get("metadata", {}).get("currencyCode", ""))

    def finances(self, start, end):
        from decimal import Decimal
        file = self.config / "finance-jpy.csv"
        if not file.exists():
            return ["", ""]
        with file.open(encoding="utf-8-sig", newline="") as f:
            table = csv.DictReader(f)
            if table.fieldnames != ["date", "confirmed_revenue_jpy", "cost_jpy"]:
                raise ValueError("finance_columns")
            daily = {}
            for row in table:
                day = date.fromisoformat(row["date"]).isoformat()
                if day in daily:
                    raise ValueError("duplicate_finance_date")
                values = tuple(Decimal(row[field]) for field in table.fieldnames[1:])
                if not all(v.is_finite() and v == v.to_integral_value() for v in values):
                    raise ValueError("invalid_finance_amount")
                daily[day] = values
        return [sum(int(v[i]) for day, v in daily.items() if start <= day <= end) for i in range(2)]

    def report(self):
        end = datetime.now(ZoneInfo("Asia/Tokyo")).date() - timedelta(days=4)
        start = (end - timedelta(days=27)).isoformat()
        end = end.isoformat()
        gsc = self.gsc(start, end)
        ga, currency = self.ga4(start, end)
        self.store_row(f"metrics:{end}", ["ok", "", start, end,
            *([sum(row[key] for row in gsc) for key in ("clicks", "impressions")] if gsc else ["", ""]),
            *ga, currency, *self.finances(start, end)])
        return {"periods": 1}

    def check(self):
        yesterday = (datetime.now(ZoneInfo("Asia/Tokyo")).date() - timedelta(days=7)).isoformat()
        checks = {"drive": lambda: next(iter(self.drive_files()), None),
                  "sheets": lambda: self.google("sheets", f"{SHEETS}/{MANAGEMENT}?fields=spreadsheetId"),
                  "gsc": lambda: self.gsc(yesterday, yesterday),
                  "ga4": lambda: self.ga4(yesterday, yesterday),
                  "wordpress": lambda: self.wordpress("check", {"domain": self.domain})}
        if self.name == "trunkroom":
            checks["legacy_sheets_read"] = lambda: self.google(
                "sheets", f"{SHEETS}/1nCjrqV_beW7bqJ95T5-w_EkjmqD85ss8Lcqmt6kY3dQ?fields=spreadsheetId")
        if self.github_intake_enabled():
            checks["github_intake"] = lambda: self.github_inbox().packages()
        statuses = {}
        for name, action in checks.items():
            try:
                action()
                statuses[name] = "ok"
            except HTTPError as e:
                statuses[name] = "http_" + str(e.code)
            except Exception as e:
                statuses[name] = type(e).__name__
        return statuses

    def github_status(self, task, ok):
        if not self.settings.get("github_reports"):
            return
        sha = self.settings["report_commit"]
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("invalid_report_commit")
        token = (self.config / "github-report.token").read_text().strip()
        request(f"https://api.github.com/repos/kattun8969/{self.repo}/statuses/{sha}", "POST",
                {"state": "success" if ok else "failure", "context": f"conoha/{self.name}/{task}",
                 "description": "ConoHa job succeeded" if ok else "ConoHa job requires local review"},
                {"Authorization": "Bearer " + token, "User-Agent": "conoha-runtime"})


def main():
    import os
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("site", choices=SITES)
    p.add_argument("task", choices=("check", "init-sheet", "ingest", "publish", "report", "init-work", "work-status", "work-read", "inspect-images"))
    p.add_argument("--sha")
    p.add_argument("--post-id", type=int)
    p.add_argument("--work-id")
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--retry-work", action="store_true")
    sources = p.add_mutually_exclusive_group()
    sources.add_argument("--expect-package-sha")
    sources.add_argument("--github-inbox-id")
    args = p.parse_args()
    if args.github_inbox_id is not None and args.task != "ingest":
        p.error("--github-inbox-id requires ingest")
    if args.retry_work and not (args.task == "ingest" and (args.expect_package_sha or args.github_inbox_id)):
        p.error("--retry-work requires a targeted ingest")
    if args.task == "work-status" and (not args.work_id or not args.status):
        p.error("work-status requires --work-id and --status")
    try:
        site = Site(Path.home(), args.site)
        if args.task == "inspect-images":
            if site.name != "trunkroom" or not args.post_id or args.post_id < 1:
                raise ValueError("invalid_image_target")
            print(json.dumps(site.wordpress("inspect-images", {"id": args.post_id, "domain": site.domain}),
                             ensure_ascii=False))
            return 0
        base = site.home / "automation-common"
        locks = base / "locks"
        locks.mkdir(mode=0o700, exist_ok=True)
        with (locks / "jobs.lock").open("a") as existing, (site.state / "run.lock").open("a") as site_lock:
            fcntl.flock(existing, fcntl.LOCK_EX)
            fcntl.flock(site_lock, fcntl.LOCK_EX)
            tracking = site.settings.get("work_tracking") is True
            cron = tracking and os.environ.get("CONOHA_COMMON_CRON") == "1" and args.task in {"ingest", "report"}
            if tracking or args.task in {"init-work", "work-status", "work-read"}:
                site.tracker = WorkTracker(site, atomic_json)
            site.retry_work = args.retry_work
            if args.task == "init-work":
                site.init_sheet(tab=site.tracker.tab, marker=site.tracker.marker, columns=WORK_COLUMNS)
                site.tracker.flush()
                return 0
            if args.task == "work-read":
                site.require_sheet(site.tracker.tab, site.tracker.marker, WORK_COLUMNS)
                values = site.sheets_values(site.tracker.tab, "A3:L2000")
                print(json.dumps({"site": site.name, "columns": WORK_COLUMNS, "rows": values, "cron_health": cron_health(values)}, ensure_ascii=False))
                return 0
            if args.task == "work-status":
                site.require_sheet(site.tracker.tab, site.tracker.marker, WORK_COLUMNS)
                if args.work_id.startswith("cron:"):
                    raise ValueError("reserved_work_id")
                row = site.tracker.load(args.work_id)
                site.tracker.update(row, status=args.status, source=row.get("source", "manual"))
                return int(not row["synced"])
            if tracking and args.task in {"ingest", "report", "publish"}:
                site.tracker.flush()
            heartbeat = None
            if cron:
                heartbeat = site.tracker.load(f"cron:{args.task}")
                site.tracker.update(heartbeat, status="実行中", last_attempt_jst=now_jst(),
                                    attempts=heartbeat["attempts"] + 1, source="cron", result="", error="")
            if args.task in {"ingest", "report", "publish"}:
                allowed = {"off": (), "monitor": ("report",), "active": ("report", "ingest", "publish")}
                if ((base / "PAUSE").exists() or (base / f"PAUSE-{site.domain}").exists()
                        or args.task not in allowed[site.settings.get("mode", "off")]):
                    if heartbeat:
                        site.tracker.update(heartbeat, status="ユーザー操作待ち", result="paused")
                    print(json.dumps({"status": "paused", "site": site.name, "task": args.task}))
                    return int(args.expect_package_sha is not None or args.github_inbox_id is not None)
            action = {"check": site.check, "init-sheet": site.init_sheet,
                      "ingest": lambda: site.ingest(args.expect_package_sha, args.github_inbox_id),
                      "publish": lambda: site.publish(args.sha or ""), "report": site.report}[args.task]
            try:
                result = action() or {}
                ok = (args.task != "check" or all(v == "ok" for v in result.values())) and not (result.get("github_errors") or result.get("drive_errors"))
                if args.task in {"ingest", "publish", "report"}:
                    site.github_status(args.task, ok)
                if heartbeat:
                    errors = result.get("drive_errors", []) + result.get("github_errors", [])
                    status = "完了" if ok else "一部完了" if result.get("processed") else "エラー"
                    site.tracker.update(heartbeat, status=status, result=json.dumps(result, ensure_ascii=False),
                                        error=errors[0]["error"] if errors else "")
                print(json.dumps({"site": site.name, "task": args.task, "result": result}))
                return int(not ok)
            except Exception as error:
                if heartbeat:
                    site.tracker.update(heartbeat, status="エラー", result="failed", error=error_code(error))
                if args.task in {"ingest", "publish", "report"}:
                    try:
                        site.github_status(args.task, False)
                    except Exception:
                        pass
                raise
    except HTTPError as e:
        print(json.dumps({"site": args.site, "task": args.task, "http_error": e.code}))
    except Exception as e:
        detail = str(e) if re.fullmatch(r"[a-z_]+", str(e)) else type(e).__name__
        print(json.dumps({"site": args.site, "task": args.task, "error": detail}))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

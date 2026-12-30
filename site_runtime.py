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
from work_tracking import WorkTracker
from github_intake import GitHubInbox, PACKAGE_ID
from auto_publish import eligible, verify_public
from report_period import report_period

class PublicationDeferred(RuntimeError):
    """WordPress confirmed the approved publication, but a later 429 needs reconciliation."""
    def __init__(self, post_id, stage, service, public_verified, ledger_sync):
        super().__init__("http_429")
        self.post_id = post_id
        self.detail = {"stage": stage, "service": service, "http_status": 429,
                       "wordpress_confirmed": True, "public_verified": public_verified,
                       "ledger_sync": ledger_sync, "next": "reconcile_only_no_republish"}


def defer_publication_429(error, post_id, stage, service, public_verified=False, ledger_sync="pending"):
    if error.code == 429:
        raise PublicationDeferred(post_id, stage, service, public_verified, ledger_sync) from error
    raise error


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
                or not {"article.json", "article.html"} <= set(names)
                or any(not re.fullmatch(r"(?:article\.(?:html|json)|[a-zA-Z0-9_-]+\.webp)", m.filename)
                       or m.file_size > 500_000 or m.is_dir() for m in members)):
            raise ValueError("invalid_zip_entries")
        for member in members:
            (target / member.filename).write_bytes(archive.read(member))
    validate(target)
    doc = json.loads((target / "article.json").read_bytes())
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

    def init_sheet(self):
        # Only create a new tab. Existing tabs are verified by their ownership marker.
        metadata = self.google("sheets", f"{SHEETS}/{MANAGEMENT}?fields=sheets(properties(title))")
        if self.tab not in {item["properties"]["title"] for item in metadata.get("sheets", [])}:
            sheet_id = 1 + randbelow(2_000_000_000)
            marker = [[f"conoha-common:v1:{self.name}"], REPORT_COLUMNS]
            self.google("sheets", f"{SHEETS}/{MANAGEMENT}:batchUpdate", method="POST", payload={
                "requests": [
                    {"addSheet": {"properties": {"sheetId": sheet_id, "title": self.tab,
                        "gridProperties": {"rowCount": 2000, "columnCount": 12}}}},
                    {"updateCells": {"start": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 0},
                        "rows": [{"values": [{"userEnteredValue": {"stringValue": cell}} for cell in row]}
                                 for row in marker], "fields": "userEnteredValue"}},
                ]})
        self.require_sheet()

    def require_sheet(self):
        marker = self.sheets_values(self.tab, "A1:L2")
        if marker != [[f"conoha-common:v1:{self.name}"], list(REPORT_COLUMNS)]:
            raise ValueError("sheet_ownership_mismatch")

    def store_row(self, key, values, *, tab=None, marker=None, columns=None):
        if tab is None:
            self.require_sheet()
            tab = self.tab
        elif self.sheets_values(tab, "A1:L2") != [[marker], list(columns)]:
            raise ValueError("sheet_ownership_mismatch")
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

    def record_job_result(self, task, result, ok, failure=None):
        """Overwrite only a dedicated latest-run row in the owned site tab."""
        if task not in {"ingest", "report", "publish"}:
            raise ValueError("invalid_job_receipt_task")
        receipt = {"at": datetime.now(ZoneInfo("Asia/Tokyo")).isoformat(timespec="seconds"),
                   "status": "ok" if ok else "error"}
        for field in ("processed", "periods", "published"):
            value = result.get(field)
            if type(value) is int and value >= 0:
                receipt[field] = value
        ids = result.get("draft_ids", [])
        if isinstance(ids, list) and all(type(i) is int and i > 0 for i in ids):
            if ids:
                receipt["draft_ids"] = ids
        for field in ("drive_errors", "github_errors"):
            value = result.get(field)
            if isinstance(value, list) and value:
                receipt[field] = len(value)
        if failure:
            # No exception message, paths, credentials, or source article data.
            receipt["error_type"] = type(failure).__name__
            if isinstance(failure, HTTPError):
                receipt["http_code"] = failure.code
        revision = Path(__file__).resolve().parent.name
        if re.fullmatch(r"[0-9a-f]{40}", revision):
            receipt["release"] = revision
        self.store_row("job:" + task, [json.dumps(receipt, ensure_ascii=True, separators=(",", ":"))])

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
            result = self.wordpress("draft", {"directory": tmp, "sha": sha, "domain": self.domain})
        if result.get("status") != "draft" or type(result.get("id")) is not int or result["id"] < 1:
            raise ValueError("invalid_wordpress_draft_receipt")
        self.store_row(sha, [result["status"], result["id"]])
        atomic_json(self.state / f"{sha}.json", result)
        return result["id"]

    def ingest_drive(self, limit, expected_sha):
        pending, errors = [], []
        for item in self.drive_files():
            if not item["name"].endswith(".ready.zip"):
                continue
            sha = item.get("sha256Checksum", "")
            if expected_sha is not None and sha != expected_sha:
                continue
            try:
                valid = bool(re.fullmatch(r"[a-f0-9]{64}", sha)) and 0 < int(item.get("size", 0)) <= 7_000_000
            except (TypeError, ValueError):
                valid = False
            if not valid:
                if expected_sha is not None:
                    raise ValueError("drive_package_metadata")
                errors.append({"error": "drive_package_metadata"})
                continue
            if expected_sha is not None or not (self.state / f"{sha}.json").is_file():
                pending.append((sha, item["id"]))
        if expected_sha is not None and not pending:
            raise ValueError("expected_drive_package_missing")
        receipts = []
        for sha, file_id in dict(pending).items():
            if len(receipts) >= limit:
                break
            data = self.google("drive", f"{DRIVE}/files/{quote(file_id, safe='')}?alt=media&supportsAllDrives=true",
                               binary=True, max_bytes=7_000_000)
            try:
                if digest(data) != sha:
                    raise ValueError("drive_package_changed")
                # Validate before any WordPress or Sheets writes. Only input errors
                # are isolated; shared-service/write failures still stop the job.
                with tempfile.TemporaryDirectory(dir=self.state) as tmp:
                    doc = unpack(data, Path(tmp))
                    if doc.get("site") != self.name:
                        raise ValueError("package_site_mismatch")
            except (ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
                if expected_sha is not None:
                    raise
                errors.append({"sha": sha, "error": type(error).__name__})
                continue
            receipts.append(self.ingest_package(data, sha))
        return receipts, errors

    def github_intake_enabled(self):
        return (self.config / "github-intake.token").exists()

    def github_inbox(self):
        return GitHubInbox(self.config / "github-intake.token", self.name)

    def ingest_github(self, limit, target, *, inbox=None, packages=None):
        inbox = inbox if inbox is not None else self.github_inbox()
        packages = inbox.packages() if packages is None else packages
        if target is not None:
            if target not in packages:
                raise ValueError("expected_github_package_missing")
            packages = {target: packages[target]}

        receipts, errors = [], []
        tracker = WorkTracker(self, atomic_json)
        tracker.flush()
        attempts = 0
        completed = 0
        # New packages first, failed fingerprints last. A bad old package
        # cannot permanently occupy every slot before fresh submissions.
        def failure_path(files):
            return self.state / f"github-failed-{inbox.fingerprint(files)}.json"

        ordered = sorted(packages.items(), key=lambda item:
                         failure_path(item[1]).stat().st_mtime if failure_path(item[1]).exists() else 0)
        for name, files in ordered:
            marker = self.state / f"github-{inbox.fingerprint(files)}.json"
            if marker.is_file():
                continue
            failed = failure_path(files)
            previous = json.loads(failed.read_bytes()) if failed.is_file() else {}
            if previous.get("quarantined") and target is None:
                continue
            if completed >= limit or attempts >= max(5, limit):
                break
            attempts += 1
            fingerprint = inbox.fingerprint(files)
            row = tracker.load(name)
            tracker.update(row, status="実行中", source="github", revision=fingerprint,
                           last_attempt_jst=datetime.now(ZoneInfo("Asia/Tokyo")).isoformat(timespec="seconds"),
                           attempts=row["attempts"] + 1, error="", result="")
            try:
                package = inbox.ready_zip(files)
                sha = digest(package)
                auto = eligible(self.name, self.settings, name, package) if self.name in {"minna", "mynewgear"} else False
                if not (self.state / f"{sha}.json").is_file():
                    receipts.append(self.ingest_package(package, sha))
                if auto:
                    self.publish_final(sha)
                verified = json.loads((self.state / f"{sha}.json").read_bytes())
                tracker.receipt(row, verified, "完了" if verified["status"] == "publish" else "検証待ち")
                atomic_json(marker, {"package_sha": sha})
                failed.unlink(missing_ok=True)
                completed += 1
            except (ValueError, KeyError, TypeError, RuntimeError, OSError) as error:
                # Record only the exception type and package ID. The article and
                # response body can contain private inputs.
                errors.append({"id": name, "error": type(error).__name__})
                if isinstance(error, RuntimeError) and error.args == ("slug_conflict",):
                    errors[-1]["error"] = "slug_conflict"
                elif isinstance(error, ValueError) and re.fullmatch(r"[a-z_]+", str(error)):
                    errors[-1]["error"] = str(error)
                elif isinstance(error, HTTPError):
                    errors[-1]["error"] = "http_" + str(error.code)
                attempt = previous.get("attempts", 0) + 1
                # A known target collision cannot clear by retrying the same input.
                quarantined = errors[-1]["error"] == "slug_conflict" or attempt >= 3
                failure = {**errors[-1], "at": datetime.now(ZoneInfo("Asia/Tokyo")).isoformat(timespec="seconds"),
                           "attempts": attempt, "quarantined": quarantined,
                           "next": "review_package_and_target" if quarantined else "retry_automatically"}
                atomic_json(failed, failure)
                tracker.update(row, status="エラー", error=failure["error"], result=failure["next"])
                try:
                    self.store_row("github-error:" + name, [json.dumps(failure, separators=(",", ":"))])
                except Exception:
                    # Keep the local receipt even if the Sheets API is unavailable.
                    pass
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

        receipts, drive_errors = ([], []) if github_inbox_id else self.ingest_drive(limit, expected_sha)
        errors = []
        remaining = limit - len(receipts)
        if expected_sha is None and remaining and self.github_intake_enabled():
            github_receipts, errors = self.ingest_github(remaining, github_inbox_id)
            receipts.extend(github_receipts)
        result = {"processed": len(receipts), "draft_ids": receipts}
        if drive_errors:
            result["drive_errors"] = drive_errors
        if errors:
            result["github_errors"] = errors
        return result

    def publish_final(self, sha, *, expected_slug=None, approved_post_id=None):
        # Only the authenticated, explicitly approved dispatch of an existing
        # trunkroom draft may publish while its global auto-publish stays off.
        targeted = (self.name == "trunkroom" and type(approved_post_id) is int
                    and approved_post_id > 0 and isinstance(expected_slug, str)
                    and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", expected_slug))
        if not targeted and (self.name not in {"minna", "mynewgear"}
                             or self.settings.get("publish_enabled") is not True):
            raise ValueError("auto_publish_disabled")
        if not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise ValueError("invalid_package_sha")
        receipt_path = self.state / f"{sha}.json"
        receipt = json.loads(receipt_path.read_bytes())
        if targeted and receipt["id"] != approved_post_id:
            raise ValueError("dispatch_post_id_mismatch")
        payload = {**receipt, "sha": sha, "domain": self.domain}
        if expected_slug is not None:
            payload["expected_slug"] = expected_slug
        # Only explicitly approved trunkroom jobs use the separate local write
        # checkpoint. It is not a public/ledger completion receipt.
        checkpoint_path = self.state / f"publish-confirmed-{sha}.json"
        checkpoint_identity = {"sha": sha, "domain": self.domain, "id": receipt["id"],
                               "snapshot": receipt["snapshot"], "slug": expected_slug}
        if targeted and checkpoint_path.is_symlink():
            raise ValueError("publication_checkpoint_symlink")
        if targeted and checkpoint_path.exists():
            checkpoint = json.loads(checkpoint_path.read_bytes())
            if checkpoint != checkpoint_identity:
                raise ValueError("publication_checkpoint_mismatch")
            # A later, separately authorized reconciliation may verify this
            # exact release. Never pass a confirmed checkpoint to the publish verb.
            result = self.wordpress("verify_release", payload)
        else:
            result = self.wordpress("publish", payload)
        if (result.get("id") != receipt["id"] or result.get("status") != "publish"
                or result.get("snapshot") != receipt["snapshot"]):
            raise ValueError("invalid_publish_receipt")
        if targeted:
            atomic_json(checkpoint_path, checkpoint_identity)
        try:
            verify_public(self.domain, result["url"], result["id"])
        except HTTPError as error:
            if targeted:
                defer_publication_429(error, result["id"], "first_public", "public_html")
            raise
        if not targeted:
            atomic_json(receipt_path, result)
        try:
            self.store_row(sha, ["publish", result["id"]])
        except HTTPError as error:
            if targeted:
                defer_publication_429(error, result["id"], "sheets_package", "google_sheets", True)
            raise
        try:
            self.store_row("published:" + sha, [json.dumps({
                "id": result["id"], "url": result["url"], "sha": sha,
                "verified_at": datetime.now(ZoneInfo("Asia/Tokyo")).isoformat(timespec="seconds")
            }, separators=(",", ":"))])
        except HTTPError as error:
            if targeted:
                defer_publication_429(error, result["id"], "sheets_published", "google_sheets", True)
            raise
        # Preserve draft receipt until both public verification and ledger
        # readbacks succeed. The checkpoint covers the intervening period.
        if targeted:
            atomic_json(receipt_path, result)
        return result["id"]

    def publish(self, sha):
        if not self.settings.get("publish_enabled") or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise ValueError("publish_not_enabled")
        self.require_sheet()
        receipt = json.loads((self.state / f"{sha}.json").read_bytes())
        result = self.wordpress("publish", {**receipt, "sha": sha, "domain": self.domain})
        self.store_row(sha, [result["status"], result["id"]])
        atomic_json(self.state / f"{sha}.json", result)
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

    def report(self, period="rolling", start=None, end=None):
        cutoff = datetime.now(ZoneInfo("Asia/Tokyo")).date() - timedelta(days=4)
        key, start, end = report_period(period, start, end, cutoff)
        gsc = self.gsc(start, end)
        ga, currency = self.ga4(start, end)
        self.store_row(key, ["ok", "", start, end,
            *([sum(row[key] for row in gsc) for key in ("clicks", "impressions")] if gsc else ["", ""]),
            *ga, currency, *self.finances(start, end)])
        return {"periods": 1, "from": start, "through": end, "period": period}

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
    p.add_argument("task", choices=("check", "init-sheet", "ingest", "publish", "report"))
    p.add_argument("--sha")
    sources = p.add_mutually_exclusive_group()
    sources.add_argument("--expect-package-sha")
    sources.add_argument("--github-inbox-id")
    p.add_argument("--period", choices=("weekly", "monthly"))
    p.add_argument("--start")
    p.add_argument("--end")
    args = p.parse_args()
    if args.period or args.start is not None or args.end is not None:
        if args.task != "report":
            p.error("period and dates require report")
        if args.period and (args.start is not None or args.end is not None):
            p.error("--period cannot be combined with --start or --end")
        if (args.start is None) != (args.end is None):
            p.error("--start and --end must be provided together")
    period = args.period or ("custom" if args.start is not None else "rolling")
    if args.github_inbox_id is not None and args.task != "ingest":
        p.error("--github-inbox-id requires ingest")
    try:
        site = Site(Path.home(), args.site)
        base = site.home / "automation-common"
        locks = base / "locks"
        locks.mkdir(mode=0o700, exist_ok=True)
        with (locks / "jobs.lock").open("a") as existing, (site.state / "run.lock").open("a") as site_lock:
            fcntl.flock(existing, fcntl.LOCK_EX)
            fcntl.flock(site_lock, fcntl.LOCK_EX)
            if args.task in {"ingest", "report", "publish"}:
                allowed = {"off": (), "monitor": ("report",), "active": ("report", "ingest", "publish")}
                if ((base / "PAUSE").exists() or (base / f"PAUSE-{site.domain}").exists()
                        or args.task not in allowed[site.settings.get("mode", "off")]):
                    print(json.dumps({"status": "paused", "site": site.name, "task": args.task}))
                    return int(args.expect_package_sha is not None or args.github_inbox_id is not None)
            action = {"check": site.check, "init-sheet": site.init_sheet,
                      "ingest": lambda: site.ingest(args.expect_package_sha, args.github_inbox_id),
                      "publish": lambda: site.publish(args.sha or ""), "report": lambda: site.report(period, args.start, args.end)}[args.task]
            try:
                result = action() or {}
                ok = (args.task != "check" or all(v == "ok" for v in result.values())) and not result.get("github_errors") and not result.get("drive_errors")
                if args.task in {"ingest", "publish"} or (args.task == "report" and period == "rolling"):
                    try:
                        site.record_job_result(args.task, result, ok)
                    except Exception as error:
                        result["telemetry_error"] = type(error).__name__
                        ok = False
                    site.github_status(args.task, ok)
                print(json.dumps({"site": site.name, "task": args.task, "result": result}))
                return int(not ok)
            except Exception as error:
                if args.task in {"ingest", "publish"} or (args.task == "report" and period == "rolling"):
                    try:
                        site.record_job_result(args.task, {}, False, error)
                    except Exception:
                        pass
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
    import sys
    status = main()
    if len(sys.argv) == 3 and sys.argv[2] == "ingest" and sys.argv[1] in SITES:
        site = Site(Path.home(), sys.argv[1])
        base = site.home / "automation-common"
        if (site.settings.get("mode") == "active" and site.settings.get("editorial_private_enabled", True)
                and not (base / "PAUSE").exists() and not (base / f"PAUSE-{site.domain}").exists()):
            from editorial_integration import after_intake
            after_intake(site)
    raise SystemExit(status)


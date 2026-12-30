"""Run narrowly scoped jobs from a private GitHub queue on ConoHa."""
from contextlib import ExitStack
import fcntl
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError
from zipfile import ZipFile

from auto_publish import eligible, verify_public
from site_runtime import SITES, Site, atomic_json, digest, PublicationDeferred, defer_publication_429
from work_tracking import WorkTracker, error_code, now_jst

EDITORIAL = Path(__file__).resolve().parent / "mynewgear-editorial"
sys.path.insert(0, str(EDITORIAL))
from mynewgear_editorial import GitHub, SLUG, validate_job  # noqa: E402

SHA = r"[a-f0-9]{64}"
OPS = {
    "intake": {"package", "package_sha", "slug"},
    "publish_new": {"package", "package_sha", "slug", "approved"},
    "publish_draft": {"package_sha", "slug", "post_id", "approved"},
    "publish_edited_draft": {"package_sha", "slug", "post_id", "approved", "job", "editorial_sha"},
    "audit_draft": {"post_id"},
    "edit": {"job"},
    "pochipp_probe": set(),
    "pochipp_diagnose": set(),
    "pochipp_yahoo_ge7_probe": set(),
    "pochipp_yahoo_search": {"query"},
    "pochipp_search": {"query"},
    "pochipp_register": {"query", "slug", "title", "itemcode", "expected_title", "approved"},
    "pochipp_yahoo_register": {"query", "slug", "title", "yahoo_itemcode", "expected_title", "approved"},
    "pochipp_register_url": {"query", "slug", "title", "product_url", "model", "approved"},
    "set_area_category": {"package_sha", "slug", "post_id", "approved"},
    "set_edited_area_category": {"package_sha", "slug", "post_id", "approved", "job", "editorial_sha"},
}
COMMON = {"id", "site", "attempt", "operation"}
SUCCESS = {"完了", "検証待ち"}


def matches(value, pattern, limit=90):
    return isinstance(value, str) and len(value) <= limit and re.fullmatch(pattern, value) is not None


def validate(item):
    op = item.get("operation")
    if not isinstance(op, str) or op not in OPS or set(item) != COMMON | OPS[op]:
        raise ValueError("dispatch_schema")
    if op.startswith("pochipp_"):
        if item["site"] != "mynewgear":
            raise ValueError("pochipp_site")
        for field, limit in (("query", 100), ("title", 150), ("expected_title", 300), ("model", 50)):
            if field in item and (not isinstance(item[field], str) or not item[field].strip()
                    or len(item[field]) > limit or any(ord(c) < 32 for c in item[field])
                    or "://" in item[field] or "<" in item[field] or ">" in item[field]):
                raise ValueError("pochipp_text")
        if "product_url" in item and not matches(item["product_url"], r"https://item\.rakuten\.co\.jp/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+/", 240):
            raise ValueError("pochipp_product_url")
        if "itemcode" in item and not matches(item["itemcode"], r"[A-Za-z0-9_-]+:[A-Za-z0-9_.-]+", 160):
            raise ValueError("pochipp_itemcode")
        if "yahoo_itemcode" in item and not matches(item["yahoo_itemcode"], r"[A-Za-z0-9_.:-]{1,160}", 160):
            raise ValueError("pochipp_yahoo_itemcode")
    if op in {"set_area_category", "set_edited_area_category", "publish_edited_draft", "audit_draft"} and item["site"] != "trunkroom":
        raise ValueError("dispatch_category_site")
    if type(item["attempt"]) is not int or not 1 <= item["attempt"] <= 20:
        raise ValueError("dispatch_attempt")
    for name in ("package", "slug", "job"):
        if name in item and not matches(item[name], SLUG):
            raise ValueError("dispatch_" + name)
    if "package_sha" in item and not matches(item["package_sha"], SHA):
        raise ValueError("dispatch_package_sha")
    if op in {"publish_edited_draft", "set_edited_area_category"} and (not item["job"].startswith("edit-")
            or not matches(item["editorial_sha"], SHA)):
        raise ValueError("dispatch_editorial_approval")
    if "approved" in item and item["approved"] is not True:
        raise ValueError("dispatch_approval_required")
    if "post_id" in item and (type(item["post_id"]) is not int or item["post_id"] < 1):
        raise ValueError("dispatch_post_id")


def lock(path, stack, *, nonblocking=False):
    handle = stack.enter_context(path.open("a"))
    fcntl.flock(handle, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))


def ensure_active(site, base):
    if (site.settings.get("mode") != "active" or (base / "PAUSE").exists()
            or (base / f"PAUSE-{site.domain}").exists()):
        raise ValueError("site_paused")


def read_package(site, item):
    if not site.github_intake_enabled():
        raise ValueError("invalid_or_disabled_github_intake")
    inbox = site.github_inbox()
    packages = inbox.packages()
    files = packages.get(item["package"])
    if files is None:
        raise ValueError("expected_github_package_missing")
    data = inbox.ready_zip(files)
    if digest(data) != item["package_sha"]:
        raise ValueError("dispatch_package_sha_mismatch")
    with ZipFile(io.BytesIO(data)) as archive:
        manifest = json.loads(archive.read("article.json"))
    if manifest["slug"] != item["slug"]:
        raise ValueError("post_slug_mismatch")
    requested = item["operation"] == "publish_new"
    if requested and manifest.get("auto_publish") is not True:
        raise ValueError("dispatch_publish_intent_required")
    auto = eligible(site.name, site.settings, item["package"], data)
    if auto != requested:
        raise ValueError("dispatch_publish_intent_mismatch")
    return inbox, files


def refresh_verified_editorial_receipt(site, item, receipt, receipt_file):
    """Re-authorize exactly the private editorial journal approved by this queue item.
    Do not accept an arbitrary current WordPress snapshot or a changed article.
    """
    if site.name != "trunkroom" or item.get("approved") is not True or receipt["id"] != item["post_id"]:
        raise ValueError("reviewed_publish_target")
    journal_file = site.state / "editorial" / (item["job"] + ".json")
    if journal_file.is_symlink() or not journal_file.is_file():
        raise ValueError("reviewed_editorial_journal_missing")
    journal = json.loads(journal_file.read_bytes())
    job = journal.get("job", {})
    after = journal.get("after", {})
    category = item.get("operation") == "set_edited_area_category"
    expected_action = "rewrite" if category else "edit_draft"
    expected_status = "publish" if category else "draft"
    if (journal.get("status") != "verified" or journal.get("id") != item["post_id"]
            or journal.get("job_sha") != item["editorial_sha"] or job.get("id") != item["job"]
            or job.get("action") != expected_action or job.get("approved") is not True
            or job.get("post_id") != item["post_id"] or job.get("slug") != item["slug"]
            or job.get("post_type", "post") != "post" or after.get("post_name") != item["slug"]
            or after.get("post_status") != expected_status or type(after.get("featured")) is not int
            or after["featured"] < 1 or not isinstance(after.get("post_content"), str)
            or "asset://" in after["post_content"]
            or not isinstance(after.get("post_title"), str)):
        raise ValueError("reviewed_editorial_journal_mismatch")
    result = site.wordpress("reviewed_snapshot", {
        **receipt, "sha": item["package_sha"], "domain": site.domain, "expected_slug": item["slug"],
        "reviewed": {key: after[key] for key in ("post_title", "post_name", "post_content", "featured")},
    })
    if (result.get("id") != item["post_id"] or result.get("status") not in {"draft", "publish"}
            or (category and result.get("status") != "publish")
            or not matches(result.get("snapshot"), SHA)):
        raise ValueError("reviewed_snapshot_unverified")
    # Retain the original package receipt until the reviewed post is checked live.
    # Subsequent publish_final rechecks the exact fingerprint under the existing locks.
    atomic_json(receipt_file, {**receipt, "snapshot": result["snapshot"]})


def package_operation(site, item):
    site.require_sheet()
    if item["operation"] == "audit_draft":
        if site.name != "trunkroom":
            raise ValueError("audit_site")
        proof = site.wordpress("draft_audit", {"id": item["post_id"], "domain": site.domain})
        if proof.get("id") != item["post_id"] or proof.get("status") not in {"draft", "publish", "pending", "private", "future", "trash"}:
            raise ValueError("audit_target_unverified")
        return {"id": proof["id"], "status": proof["status"], "image_count": proof["image_count"],
                "audit": json.dumps(proof, ensure_ascii=False, separators=(",", ":"))}
    sha = item["package_sha"]
    receipt_file = site.state / f"{sha}.json"
    if item["operation"] not in {"publish_draft", "publish_edited_draft", "set_area_category", "set_edited_area_category"}:
        inbox, files = read_package(site, item)
        _, errors = site.ingest_github(1, item["package"], inbox=inbox, packages={item["package"]: files})
        if errors:
            raise ValueError(errors[0]["error"])
    if not receipt_file.is_file():
        raise ValueError("package_receipt_missing")
    receipt = json.loads(receipt_file.read_bytes())
    if item["operation"] in {"set_area_category", "set_edited_area_category"}:
        if site.name != "trunkroom" or receipt["id"] != item["post_id"] or item.get("approved") is not True or receipt["status"] != "publish":
            raise ValueError("dispatch_category_target")
        if item["operation"] == "set_edited_area_category":
            refresh_verified_editorial_receipt(site, item, receipt, receipt_file)
            receipt = json.loads(receipt_file.read_bytes())
        result = site.wordpress("set_area_category", {**receipt, "sha": sha, "domain": site.domain,
                                                      "expected_slug": item["slug"]})
        if result.get("id") != item["post_id"] or result.get("status") != "publish" or result.get("category") != "area":
            raise ValueError("category_unverified")
        verify_public(site.domain, result["url"], result["id"])
        return result
    ledger_sync = "unknown"
    if item["operation"] in {"publish_draft", "publish_edited_draft"}:
        if receipt["id"] != item["post_id"]:
            raise ValueError("dispatch_post_id_mismatch")
        if item.get("approved") is not True:
            raise ValueError("dispatch_approval_required")
        if site.name != "trunkroom" and site.settings.get("publish_enabled") is not True:
            raise ValueError("publish_not_enabled")
        if receipt["status"] != "publish":
            if item["operation"] == "publish_edited_draft":
                refresh_verified_editorial_receipt(site, item, receipt, receipt_file)
            if site.name == "trunkroom":
                site.publish_final(sha, expected_slug=item["slug"], approved_post_id=item["post_id"])
            else:
                site.publish_final(sha, expected_slug=item["slug"])
            receipt = json.loads(receipt_file.read_bytes())
            ledger_sync = "verified"
    if item["operation"] != "intake" or receipt["status"] == "publish":
        if receipt["status"] != "publish":
            raise ValueError("publication_unverified")
        verified = site.wordpress("verify_release", {**receipt, "sha": sha, "domain": site.domain,
                                                   "expected_slug": item["slug"]})
        targeted = (site.name == "trunkroom" and item["operation"] in {"publish_draft", "publish_edited_draft"}
                    and item.get("approved") is True)
        if targeted and (verified.get("id") != receipt["id"] or verified.get("status") != "publish"
                         or verified.get("snapshot") != receipt["snapshot"]):
            raise ValueError("invalid_publish_receipt")
        try:
            verify_public(site.domain, verified["url"], verified["id"])
        except HTTPError as error:
            if targeted:
                defer_publication_429(error, verified["id"], "final_public", "public_html", False, ledger_sync)
            raise
        receipt["url"] = verified["url"]
    return receipt


def editorial_operation(site, item, github, ref):
    root = f"dispatch/editorial/{site.name}"
    queue = json.loads(github.file(f"{root}/jobs.json", ref, 65_536))
    if queue.get("schema") != 1 or queue.get("site") != site.name or not isinstance(queue.get("jobs"), list):
        raise ValueError("queue_schema")
    matching = [job for job in queue["jobs"] if isinstance(job, dict) and job.get("id") == item["job"]]
    if len(matching) != 1:
        raise ValueError("dispatch_editorial_job_missing_or_duplicate")
    job = validate_job(matching[0], site.name, private=True)
    result = subprocess.run(
        [sys.executable, str(EDITORIAL / "mynewgear_editorial.py"), "--private-queue", "--execute",
         "--site", site.name, "--job", job["id"], "--dispatch-ref", ref],
        capture_output=True, text=True, timeout=420, check=False)
    lines = result.stdout.splitlines()
    final = json.loads(lines[-1]) if lines else {}
    if result.returncode or final.get("status") not in {"verified", "already_verified"}:
        raise ValueError(error_code(ValueError(final.get("reason") or final.get("status") or "editorial_unverified")))
    if final.get("post_id") != job["post_id"]:
        raise ValueError("dispatch_post_id_mismatch")
    return {"id": final["post_id"], "status": final["wp_status"], "url": final.get("url", ""),
            "image_count": final.get("body_images", 0)}


def run_item(site, base, item, github, ref):
    with ExitStack() as stack:
        lock(site.root / "common-releases/deploy.lock", stack, nonblocking=True)
        ensure_active(site, base)
        with ExitStack() as common:
            lock(base / "locks/jobs.lock", common)
            ensure_active(site, base)
            tracker = WorkTracker(site, atomic_json)
            key = item["id"]
            row = tracker.load(key)
            if not row.get("synced") and row["attempts"]:
                tracker.mirror(tracker.folder / (key + ".json"), row)
            serial = item.get("attempt")
            if type(serial) is not int or not 1 <= serial <= 20:
                serial = 1
            previous = row.get("dispatch_attempt", 0)
            item_sha = digest(json.dumps(item, sort_keys=True).encode())
            recovering = (serial == previous and row["status"] == "実行中"
                          and row.get("dispatch_item_sha") == item_sha)
            if recovering:
                ref = row["revision"]
            if row["status"] in SUCCESS or (not recovering and serial != previous + 1):
                return
            if not recovering:
                tracker.update(row, status="実行中", last_attempt_jst=now_jst(), attempts=row["attempts"] + 1,
                               dispatch_attempt=serial, dispatch_item_sha=item_sha, revision=ref, source="github_dispatch",
                               wp_id=item.get("post_id", "") if type(item.get("post_id")) is int else "",
                               error="", result="")
            try:
                validate(item)
                if item["operation"] == "edit":
                    common.close()
                    result = editorial_operation(site, item, github, ref)
                    lock(base / "locks/jobs.lock", common)
                else:
                    lock(site.state / "run.lock", common)
                    if item["operation"].startswith("pochipp_"):
                        payload = {"domain": site.domain, **{k:v for k,v in item.items()
                                   if k in {"query", "slug", "title", "itemcode", "yahoo_itemcode", "expected_title", "approved", "product_url", "model"}}}
                        result = site.wordpress(item["operation"], payload)
                        if item["operation"] in {"pochipp_register", "pochipp_register_url", "pochipp_yahoo_register"}:
                            if result.get("status") != "publish" or type(result.get("id")) is not int:
                                raise ValueError("pochipp_registration_unverified")
                        elif result.get("status") != "verified":
                            raise ValueError("pochipp_probe_unverified")
                        result["audit"] = json.dumps(result.get("probe", result.get("evidence", {})), ensure_ascii=False)
                    else:
                        result = package_operation(site, item)
                verified = result["status"] == "publish" or item["operation"] in {"edit", "audit_draft", "pochipp_probe", "pochipp_search", "pochipp_diagnose", "pochipp_yahoo_ge7_probe", "pochipp_yahoo_search"}
                tracker.update(row, status="完了" if verified else "検証待ち",
                               wp_id=result["id"], wp_status=result["status"], result=result.get("audit", result.get("url", "")),
                               image_count=result.get("image_count", ""), error="")
            except PublicationDeferred as pending:
                common.close()
                lock(base / "locks/jobs.lock", common)
                tracker.update(row, status="検証待ち", wp_id=pending.post_id, wp_status="publish",
                               error="http_429", result=json.dumps(pending.detail, ensure_ascii=False))
            except (HTTPError, OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                common.close()
                lock(base / "locks/jobs.lock", common)
                tracker.update(row, status="エラー", error=error_code(error), result="correct_and_increment_attempt")


def main():
    os.umask(0o077)
    home = Path.home()
    base = home / "automation-common"
    try:
        with ExitStack() as stack:
            lock(base / "locks/dispatch.lock", stack, nonblocking=True)
            github = GitHub(home / "minna-system/config/github-intake.token", "minna")
            repository = github.get("")
            if repository.get("private") is not True or repository.get("full_name") != "kattun8969/conoha-intake":
                raise ValueError("dispatch_private_repo_required")
            ref = github.get("/commits/main").get("sha")
            if not matches(ref, r"[a-f0-9]{40}"):
                raise ValueError("dispatch_ref")
            doc = json.loads(github.file("dispatch/jobs.json", ref, 65_536))
            jobs = doc.get("jobs")
            if doc.get("schema") != 1 or not isinstance(jobs, list) or len(jobs) > 100:
                raise ValueError("dispatch_queue_schema")
            # Separate release-gated queue: older dispatchers ignore this field.
            reviewed = doc.get("reviewed_drafts", [])
            if (not isinstance(reviewed, list) or len(reviewed) > 20
                    or any(not isinstance(item, dict) or item.get("operation") not in {"publish_edited_draft", "audit_draft"}
                           for item in reviewed)):
                raise ValueError("reviewed_dispatch_queue_schema")
            jobs = jobs + reviewed
            seen = set()
            for item in jobs:
                if (not isinstance(item, dict) or not matches(item.get("id"), r"now-" + SLUG)
                        or not isinstance(item.get("site"), str) or item["site"] not in SITES
                        or item["id"] in seen):
                    raise ValueError("dispatch_queue_identity")
                seen.add(item["id"])
            for item in jobs:
                try:
                    run_item(Site(home, item["site"]), base, item, github, ref)
                except BlockingIOError:
                    continue
                except (OSError, ValueError, RuntimeError) as error:
                    print(now_jst(), item["id"], error_code(error), flush=True)
            # Isolate Pochipp diagnostics from the production article queue.
            try:
                probes = doc.get("pochipp_jobs", [])
                if not isinstance(probes, list) or len(probes) > 10:
                    raise ValueError("pochipp_queue_schema")
                for item in probes:
                    if (not isinstance(item, dict) or not matches(item.get("id"), r"now-" + SLUG)
                            or item.get("id") in seen or item.get("operation") not in {"pochipp_probe","pochipp_search","pochipp_diagnose","pochipp_yahoo_ge7_probe","pochipp_yahoo_search","pochipp_yahoo_register","pochipp_register","pochipp_register_url"}):
                        raise ValueError("pochipp_queue_identity")
                    validate(item)
                    seen.add(item["id"])
                    run_item(Site(home, "mynewgear"), base, item, github, ref)
            except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
                print(now_jst(), "pochipp_dispatch", error_code(error), flush=True)
            # Isolate the SNS queue from WordPress jobs and run it last.
            try:
                import sns_loader
                sns_loader.run(github, ref, Site(home,"trunkroom"), base, ensure_active)
            except Exception as error:
                print(now_jst(), "sns_dispatch", error_code(error), flush=True)
    except BlockingIOError:
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        print(now_jst(), error_code(error), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



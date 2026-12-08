"""Apply site-bound WordPress editorial jobs from GitHub on ConoHa."""
import argparse
import base64
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

DOMAINS = {"mynewgear": "mynewgear.cyou", "trunkroom": "trunkroom-navi.click", "minna": "kajiplus.info"}
PRIVATE_REPO = "https://api.github.com/repos/kattun8969/conoha-intake"
VALIDATION_POSTS = {"trunkroom": 2698, "mynewgear": 1462, "minna": 471}
PROTECTED = {"mynewgear": {1433, 1435, 1436, 1438}, "minna": {448, 451, 452}}
REPO = "https://api.github.com/repos/kattun8969/mynewgear"
QUEUE = "articles/conoha-jobs.json"
MASTER = "data/product-master.json"
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
IMAGE = r"[a-zA-Z0-9_-]+\.(?:webp|png|jpe?g)"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True).encode()


def validate_job(job, site="mynewgear", private=False):
    if not isinstance(job, dict) or set(job) - {
        "id", "action", "slug", "post_id", "title", "body", "section", "products",
        "assets", "featured_image", "replace_images", "direct_links", "require_affiliate", "approved", "post_type"
    }:
        raise ValueError("job_schema")
    for name in ("id", "slug"):
        if not isinstance(job.get(name), str) or len(job[name]) > 90 or not re.fullmatch(SLUG, job[name]):
            raise ValueError("job_slug")
    action = job.get("action")
    post_id = job.get("post_id")
    kind = job.get("post_type", "page" if action == "rewrite_top" else "post")
    if kind not in ("post", "page", "minna_machine"):
        raise ValueError("job_post_type")
    if kind != "post" and (not private or job.get("approved") is not True or action not in ("rewrite", "edit_draft", "rewrite_top")):
        raise ValueError("job_post_type_authorization")
    if kind == "minna_machine" and site != "minna":
        raise ValueError("job_post_type_site")
    if action == "rewrite_top" and kind != "page":
        raise ValueError("job_top_type")
    if (action not in ("create", "publish_draft", "rewrite", "edit_draft", "rewrite_top")
            or (action == "create" and post_id is not None)
            or (action != "create" and (type(post_id) is not int or post_id < 1 or post_id in PROTECTED.get(site, set())))):
        raise ValueError("job_target")
    if private:
        if action not in ("rewrite", "edit_draft", "rewrite_top"):
            raise ValueError("private_action_not_allowed")
        if action in ("rewrite", "rewrite_top") and job.get("approved") is not True:
            raise ValueError("rewrite_approval_required")
        if action == "edit_draft" and job.get("approved") is not True:
            raise ValueError("draft_edit_authorization_required")
        if action == "rewrite_top" and (not job.get("section") or "title" in job):
            raise ValueError("top_section_required")
    elif action in ("edit_draft", "rewrite_top") or "approved" in job:
        raise ValueError("private_queue_required")
    if site != "mynewgear" and job.get("products"):
        raise ValueError("cross_site_product_master_not_supported")
    if site != "mynewgear" and ("title" in job or (job.get("body") and not job.get("section"))):
        if not (private and action in ("rewrite", "edit_draft") and job.get("approved") is True):
            raise ValueError("cross_site_edit_authorization_required")
    if private and not job["id"].startswith("edit-"):
        raise ValueError("private_editorial_id_prefix")
    if action == "create" and not str(job.get("title", "")).strip():
        raise ValueError("job_title")
    if "title" in job and (not isinstance(job["title"], str) or not job["title"].strip() or len(job["title"]) > 200):
        raise ValueError("job_title")
    if action in ("create", "publish_draft") and (not job.get("body") or "section" in job):
        raise ValueError("job_body_required")
    if "section" in job and (not job.get("body") or not re.fullmatch(SLUG, job["section"])):
        raise ValueError("job_section")
    assets = job.get("assets", {})
    if not isinstance(assets, dict) or len(assets) > 8:
        raise ValueError("job_assets")
    for name in assets:
        if not re.fullmatch(IMAGE, name):
            raise ValueError("asset_filename")
    if "featured_image" in job and job["featured_image"] not in assets:
        raise ValueError("unknown_featured_image")
    replacements = job.get("replace_images", {})
    if not isinstance(replacements, dict) or any(
            not re.fullmatch(rf"https://{re.escape(DOMAINS[site])}/wp-content/uploads/[^\s\"'<>]+", url)
            or name not in assets for url, name in replacements.items()):
        raise ValueError("image_replacement")
    for field in ("products", "direct_links"):
        keys = job.get(field, [])
        if not isinstance(keys, list) or len(keys) > 12 or not all(
                isinstance(key, str) and len(key) <= 90 and re.fullmatch(SLUG, key) for key in keys
        ) or len(set(keys)) != len(keys):
            raise ValueError("job_" + field)
    if "require_affiliate" in job and type(job["require_affiliate"]) is not bool:
        raise ValueError("job_affiliate")
    if action in ("rewrite", "edit_draft", "rewrite_top") and not (job.get("body") or replacements or job.get("featured_image") or job.get("products") or job.get("direct_links")):
        raise ValueError("empty_rewrite")
    return job


class GitHub:
    def __init__(self, token_file, site=None):
        self.site = site
        self.base = PRIVATE_REPO if site else REPO
        if site and (token_file.is_symlink() or not token_file.is_file() or token_file.stat().st_mode & 0o077):
            raise ValueError("private_queue_token_permissions")
        self.token = token_file.read_text().strip() if token_file.is_file() else ""
        if site and not re.fullmatch(r"[A-Za-z0-9_]{20,255}", self.token):
            raise ValueError("private_queue_token_invalid")
        self.opener = build_opener(NoRedirect())

    def get(self, endpoint):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "conoha-mynewgear-editorial"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        with self.opener.open(Request(self.base + endpoint, headers=headers), timeout=20) as response:
            data = response.read(6_000_001)
        if len(data) > 6_000_000:
            raise ValueError("github_response_too_large")
        return json.loads(data)

    def file(self, path, ref, limit, expected_sha=None):
        obj = self.get("/contents/" + quote(path, safe="/") + "?ref=" + ref)
        if obj.get("encoding") != "base64" or type(obj.get("size")) is not int or obj["size"] > limit:
            raise ValueError("github_file_invalid")
        data = base64.b64decode("".join(obj["content"].split()), validate=True)
        sha = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if len(data) != obj["size"] or sha != obj.get("sha") or (expected_sha and sha != expected_sha):
            raise ValueError("github_blob_mismatch")
        return data


def source(github, ref, job, spec, limit):
    if not isinstance(spec, dict) or set(spec) != {"path", "sha"}:
        raise ValueError("source_schema")
    path, sha = spec["path"], spec["sha"]
    if (not isinstance(path, str) or not re.fullmatch(r"[a-zA-Z0-9_./-]+", path)
            or any(part in ("", ".", "..") for part in path.split("/"))
            or not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha)):
        raise ValueError("source_path")
    if github.site:
        if not path.startswith(f"editorial/{github.site}/{job['slug']}/"):
            raise ValueError("source_target_mismatch")
    else:
        parts = path.split("/")
        if len(parts) < 3 or parts[0] != "articles" or parts[1] not in (
                job["slug"], job["slug"].removesuffix("-soundmake")):
            raise ValueError("source_target_mismatch")
    return github.file(path, ref, limit, sha)


def wp(home, user, directory, payload):
    wordpress = (home / "public_html" / DOMAINS[payload["site"]]).resolve()
    if (wordpress.parent != (home / "public_html").resolve()
            or not (wordpress / "wp-config.php").is_file()):
        raise ValueError("wordpress_path")
    request = directory / "request.json"
    request.write_bytes(encode(payload))
    php = os.environ.get("MNG_PHP_BIN", "php")
    command = [php, str(home / "automation-common/bin/wp-cli.phar"), f"--path={wordpress}",
               f"--user={user}", "eval-file", str(Path(__file__).with_name("mynewgear_editorial.php")), str(request)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    lines = [line[5:] for line in result.stdout.splitlines() if line.startswith("MNG: ")]
    if result.returncode or len(lines) != 1:
        raise RuntimeError("wordpress_result_unconfirmed")
    return json.loads(lines[0])


def submit(home, user, state, github, ref, master, job, execute, recovery, site, private):
    validate_job(job, site, private)
    journal = state / (job["id"] + ".json")
    job_sha = hashlib.sha256(encode(job)).hexdigest()
    if not recovery and journal.is_file() and not journal.is_symlink():
        saved = json.loads(journal.read_bytes())
        if saved["job_sha"] != job_sha:
            raise ValueError("job_id_reused")
        if saved["status"] in {"verified", "restored"}:
            return {"status": "already_verified" if saved["status"] == "verified" else "restored",
                    "post_id": saved["id"], "url": saved.get("url", saved["before"]["url"]),
                    "wp_status": saved["before" if saved["status"] == "restored" else "after"]["post_status"],
                    "featured_image": saved["after"]["featured"],
                    "body_images": len(saved["proof"]["body_images"]),
                    "added_links": len(saved["proof"]["added_links"])}
    # Recovery uses the private journal, so GitHub changes cannot alter the restore target.
    with tempfile.TemporaryDirectory(dir=state) as name:
        directory = Path(name)
        payload = {"site": site, "job": job, "journal": str(journal), "operation": recovery or ("apply" if execute else "check")}
        if not recovery:
            payload["master"] = master
            payload["body"] = source(github, ref, job, job["body"], 200_000).decode() if job.get("body") else None
            payload["asset_files"] = {}
            for filename, spec in job.get("assets", {}).items():
                data = source(github, ref, job, spec, 2_000_000)
                target = directory / filename
                target.write_bytes(data)
                payload["asset_files"][filename] = {"path": str(target), "sha": hashlib.sha256(data).hexdigest()}
            payload["job_sha"] = job_sha
        result = wp(home, user, directory, payload)
    return result


def write_job_receipt(path, receipt):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(encode(receipt))
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def private_github(home, site, config):
    # The deployed runtime already uses the same read-only private repository
    # credential for its release control manifest.
    dedicated = config / "editorial-intake.token"
    token = dedicated if dedicated.exists() else home / "minna-system/config/github-intake.token"
    github = GitHub(token, site)
    if github.get("").get("visibility") != "private":
        raise ValueError("editorial_repository_not_private")
    return github


def run(home, execute, job_id, recovery, site="mynewgear", private=False, dispatch_ref=None):
    if site != "mynewgear" and not private:
        raise ValueError("private_queue_required")
    cfg = home / (site + "-system/config")
    common = home / "automation-common"
    runtime = home / (site + "-system/common-runtime-state")
    config = json.loads((cfg / "common-runtime.json").read_bytes())
    if config.get("mode") != "active" or (common / "PAUSE").exists() or (common / f"PAUSE-{DOMAINS[site]}").exists():
        raise ValueError("site_paused")
    if private and execute and config.get("editorial_private_enabled", True) is not True:
        raise ValueError("private_queue_writes_disabled")
    user = config.get("wp_user_id")
    if type(user) is not int or user < 1:
        raise ValueError("invalid_wp_user_id")
    state = runtime / "editorial"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_root = common / "locks"
    lock_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if recovery and not job_id:
        raise ValueError("recovery_job_required")
    with (lock_root / "jobs.lock").open("a") as lock, (runtime / "run.lock").open("a") as site_lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fcntl.flock(site_lock, fcntl.LOCK_EX)
        github = None
        invalid = 0
        if recovery:
            if not re.fullmatch(SLUG, job_id):
                raise ValueError("job_id")
            saved = json.loads((state / (job_id + ".json")).read_bytes())
            jobs, ref, master = [saved["job"]], None, None
        else:
            if private:
                github = private_github(home, site, cfg)
            else:
                github = GitHub(cfg / "github-intake.token")
            ref = dispatch_ref or github.get("/commits/main").get("sha")
            if not isinstance(ref, str) or not re.fullmatch(r"[a-f0-9]{40}", ref):
                raise ValueError("github_ref")
            root = (f"dispatch/editorial/{site}" if dispatch_ref else f"editorial/{site}") if private else ""
            queue = json.loads(github.file(f"{root}/jobs.json" if private else QUEUE, ref, 65_536))
            if queue.get("schema") != 1 or queue.get("site") != site or not isinstance(queue.get("jobs"), list):
                raise ValueError("queue_schema")
            document_jobs = queue["jobs"]
            if len(document_jobs) > 100:
                raise ValueError("queue_duplicate_or_limit")
            ids = [job.get("id") for job in document_jobs
                   if isinstance(job, dict) and isinstance(job.get("id"), str)]
            duplicates = {identity for identity in ids if ids.count(identity) > 1}
            if duplicates and not private:
                raise ValueError("queue_duplicate_or_limit")
            jobs = []
            for item in document_jobs:
                identity = item.get("id") if isinstance(item, dict) else None
                if job_id and identity != job_id:
                    continue
                try:
                    validate_job(item, site, private)
                    if identity in duplicates:
                        raise ValueError("queue_duplicate_job")
                except (ValueError, TypeError) as exc:
                    if not private:
                        raise
                    invalid += 1
                    safe_id = identity if isinstance(identity, str) and len(identity) <= 90 and re.fullmatch(SLUG, identity) else ""
                    print(json.dumps({"job": safe_id, "site": site, "status": "error", "reason": error_code(exc),
                                      "time": datetime.now(timezone.utc).isoformat(), "revision": ref}), flush=True)
                else:
                    jobs.append(item)
            if job_id and not jobs and not invalid:
                raise ValueError("job_not_found")
            master = {"products": []}
            if not private or any(job.get("products") or job.get("direct_links") for job in jobs):
                path = f"{root}/product-master.json" if private else MASTER
                master = json.loads(github.file(path, ref, 65_536))
                if master.get("schema") != 1 or master.get("site") != site or not isinstance(master.get("products"), list):
                    raise ValueError("product_master_schema")
        failures = invalid
        receipt_dir = state / "receipts"
        if private and execute:
            receipt_dir.mkdir(mode=0o700, exist_ok=True)
        for job in jobs:
            tracked = private and execute and not recovery
            receipt_path = receipt_dir / (job["id"] + ".json")
            previous = json.loads(receipt_path.read_bytes()) if tracked and receipt_path.is_file() else {}
            fingerprint = hashlib.sha256(encode(job)).hexdigest()
            if previous and previous["job_sha"] != fingerprint:
                print(json.dumps({"job": job["id"], "site": site, "status": "error",
                                  "reason": "job_id_reused", "next": "register_new_job_id",
                                  "time": datetime.now(timezone.utc).isoformat(), "revision": ref}), flush=True)
                failures += 1
                continue
            attempts = previous.get("attempts", 0)
            if previous.get("quarantined") and job_id is None:
                continue
            try:
                result = submit(home, user, state, github, ref, master, job, execute, recovery, site, private)
            except (OSError, subprocess.TimeoutExpired, ValueError, RuntimeError, KeyError) as exc:
                result = {"status": "error", "reason": error_code(exc)}
            if job.get("post_id") and not result.get("post_id"):
                result["post_id"] = job["post_id"]
            ok = result["status"] in {"ready", "verified", "already_verified", "restored"}
            failures += not ok
            receipt = {"time": datetime.now(timezone.utc).isoformat(), "job": job["id"],
                       "revision": ref or "", "site": site, **result}
            if tracked and result["status"] != "already_verified":
                attempts += 1
                action = "review_job" if not ok else "confirmed"
                terminal = result["status"] in {"recovery_required", "verification_failed_restored"}
                receipt.update(attempts=attempts, next=action, job_sha=fingerprint,
                               quarantined=not ok and (attempts >= 3 or terminal))
                write_job_receipt(receipt_path, receipt)
            print(json.dumps(receipt, ensure_ascii=False), flush=True)
        return int(bool(failures))


def error_code(exc):
    if isinstance(exc, HTTPError):
        return f"github_http_{exc.code}"
    return str(exc) if re.fullmatch(r"[a-z_]+", str(exc)) else type(exc).__name__


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--job")
    parser.add_argument("--dispatch-ref")
    parser.add_argument("--site", choices=DOMAINS, default="mynewgear")
    parser.add_argument("--private-queue", action="store_true")
    parser.add_argument("--home", type=Path, default=Path.home())
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify", dest="recovery", action="store_const", const="verify")
    modes.add_argument("--restore", dest="recovery", action="store_const", const="restore")
    args = parser.parse_args()
    if args.dispatch_ref and (not args.private_queue or not args.job or args.recovery):
        parser.error("--dispatch-ref requires a single private queue job")
    try:
        return run(args.home.resolve(), args.execute, args.job, args.recovery, args.site, args.private_queue, args.dispatch_ref)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(json.dumps({"status": "error", "reason": error_code(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

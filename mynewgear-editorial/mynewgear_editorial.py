"""Consume explicit mynewgear editorial jobs from GitHub on the ConoHa host."""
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

DOMAIN = "mynewgear.cyou"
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


def validate_job(job):
    if not isinstance(job, dict) or set(job) - {
        "id", "action", "slug", "post_id", "title", "body", "section", "products",
        "assets", "featured_image", "replace_images", "direct_links", "require_affiliate"
    }:
        raise ValueError("job_schema")
    for name in ("id", "slug"):
        if not isinstance(job.get(name), str) or len(job[name]) > 90 or not re.fullmatch(SLUG, job[name]):
            raise ValueError("job_slug")
    action = job.get("action")
    post_id = job.get("post_id")
    if (action not in ("create", "publish_draft", "rewrite")
            or (action == "create" and post_id is not None)
            or (action != "create" and (type(post_id) is not int or post_id < 1 or post_id in {1433, 1435, 1436}))):
        raise ValueError("job_target")
    if action == "create" and not str(job.get("title", "")).strip():
        raise ValueError("job_title")
    if "title" in job and (not isinstance(job["title"], str) or not job["title"].strip() or len(job["title"]) > 200):
        raise ValueError("job_title")
    if action != "rewrite" and (not job.get("body") or "section" in job):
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
            not re.fullmatch(r"https://mynewgear\.cyou/wp-content/uploads/[^\s\"'<>]+", url)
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
    if action == "rewrite" and not (job.get("body") or replacements or job.get("featured_image") or job.get("products") or job.get("direct_links")):
        raise ValueError("empty_rewrite")
    return job


class GitHub:
    def __init__(self, token_file):
        self.token = token_file.read_text().strip() if token_file.is_file() else ""
        self.opener = build_opener(NoRedirect())

    def get(self, endpoint):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "conoha-mynewgear-editorial"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        with self.opener.open(Request(REPO + endpoint, headers=headers), timeout=20) as response:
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
    if (not isinstance(path, str) or not re.fullmatch(r"articles/[a-z0-9-]+/[a-zA-Z0-9_./-]+", path)
            or any(part in ("", ".", "..") for part in path.split("/"))
            or not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha)):
        raise ValueError("source_path")
    if path.split("/")[1] not in (job["slug"], job["slug"].removesuffix("-soundmake")):
        raise ValueError("source_target_mismatch")
    return github.file(path, ref, limit, sha)


def wp(home, user, directory, payload):
    wordpress = (home / "public_html" / DOMAIN).resolve()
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


def submit(home, user, state, github, ref, master, job, execute, recovery):
    validate_job(job)
    journal = state / (job["id"] + ".json")
    job_sha = hashlib.sha256(encode(job)).hexdigest()
    if not recovery and journal.is_file() and not journal.is_symlink():
        saved = json.loads(journal.read_bytes())
        if saved["job_sha"] != job_sha:
            raise ValueError("job_id_reused")
        if saved["status"] in {"verified", "restored"}:
            return {"status": "already_verified" if saved["status"] == "verified" else "restored",
                    "post_id": saved["id"], "url": saved.get("url", saved["before"]["url"])}
    # Recovery uses the private journal, so GitHub changes cannot alter the restore target.
    with tempfile.TemporaryDirectory(dir=state) as name:
        directory = Path(name)
        payload = {"job": job, "journal": str(journal), "operation": recovery or ("apply" if execute else "check")}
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


def run(home, execute, job_id, recovery):
    cfg = home / "mynewgear-system/config"
    common = home / "automation-common"
    runtime = home / "mynewgear-system/common-runtime-state"
    config = json.loads((cfg / "common-runtime.json").read_bytes())
    if config.get("mode") != "active" or (common / "PAUSE").exists() or (common / f"PAUSE-{DOMAIN}").exists():
        raise ValueError("site_paused")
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
        github = GitHub(cfg / "github-intake.token")
        if recovery:
            if not re.fullmatch(SLUG, job_id):
                raise ValueError("job_id")
            saved = json.loads((state / (job_id + ".json")).read_bytes())
            jobs, ref, master = [saved["job"]], None, None
        else:
            ref = github.get("/commits/main").get("sha")
            if not isinstance(ref, str) or not re.fullmatch(r"[a-f0-9]{40}", ref):
                raise ValueError("github_ref")
            queue = json.loads(github.file(QUEUE, ref, 65_536))
            master = json.loads(github.file(MASTER, ref, 65_536))
            if queue.get("schema") != 1 or queue.get("site") != "mynewgear" or not isinstance(queue.get("jobs"), list):
                raise ValueError("queue_schema")
            if master.get("schema") != 1 or master.get("site") != "mynewgear" or not isinstance(master.get("products"), list):
                raise ValueError("product_master_schema")
            jobs = [validate_job(job) for job in queue["jobs"]]
            if len({job["id"] for job in jobs}) != len(jobs) or len(jobs) > 100:
                raise ValueError("queue_duplicate_or_limit")
            if job_id:
                jobs = [job for job in jobs if job["id"] == job_id]
                if not jobs:
                    raise ValueError("job_not_found")
        failures = 0
        for job in jobs:
            try:
                result = submit(home, user, state, github, ref, master, job, execute, recovery)
            except (OSError, subprocess.TimeoutExpired, ValueError, RuntimeError, KeyError) as exc:
                result = {"status": "error", "reason": error_code(exc)}
            failures += result["status"] not in {"ready", "verified", "already_verified", "restored"}
            print(json.dumps({"time": datetime.now(timezone.utc).isoformat(), "job": job["id"], **result},
                             ensure_ascii=False), flush=True)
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
    parser.add_argument("--home", type=Path, default=Path.home())
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify", dest="recovery", action="store_const", const="verify")
    modes.add_argument("--restore", dest="recovery", action="store_const", const="restore")
    args = parser.parse_args()
    try:
        return run(args.home.resolve(), args.execute, args.job, args.recovery)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(json.dumps({"status": "error", "reason": error_code(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

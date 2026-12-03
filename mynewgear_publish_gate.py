#!/usr/bin/env python3
"""ConoHa mynewgear: explicit allowlist-gated publishing via existing site_runtime.py.

- Default dry-run; no WordPress mutations unless --execute is provided.
- Reads private approvals from mynewgear-system/config/publish-approvals.json.
- Only releases approved package SHA with matching WP post_id, slug and draft status.
- Never publishes test slugs; never logs private credentials.
- Existing site_runtime.publish() rechecks package SHA and original snapshot.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SHA = re.compile(r"^[a-f0-9]{64}$")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TEST_IDS = {1435, 1436}
TEST_SLUG_PREFIXES = ("conoha-image-test-", "conoha-cron-test-", "mng-preview-", "zoom-neurig-cron-test")


def read_approvals(path):
    if not path.is_file():
        return []
    if path.is_symlink():
        raise ValueError("approval_config_symlink_forbidden")
    st = path.stat()
    if st.st_mode & 0o077:
        raise ValueError("approval_config_must_be_owner_only")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != 1:
        raise ValueError("approval_schema_invalid")
    items = doc.get("approvals", [])
    if not isinstance(items, list) or len(items) > 100:
        raise ValueError("approval_list_invalid")
    keys = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("approval_entry_invalid")
        sha, slug, post_id = item.get("sha256"), item.get("slug"), item.get("post_id")
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("approval_sha_invalid")
        if not isinstance(slug, str) or not SLUG.fullmatch(slug):
            raise ValueError("approval_slug_invalid")
        if type(post_id) is not int or post_id <= 0 or post_id in TEST_IDS:
            raise ValueError("approval_post_id_invalid")
        if slug.startswith(TEST_SLUG_PREFIXES) or "test" in slug:
            raise ValueError("test_article_not_allowed")
        if sha in keys:
            raise ValueError("duplicate_approval_sha")
        keys.add(sha)
    return items


def cli_post(home, post_id):
    phar = home / "automation-common" / "bin" / "wp-cli.phar"
    root = home / "public_html" / "mynewgear.cyou"
    if not root.joinpath("wp-config.php").is_file() or not phar.is_file():
        raise RuntimeError("wordpress_not_found")
    cmd = ["php", str(phar), "--path=" + str(root),
           "--skip-plugins", "--skip-themes", "post", "get", str(post_id),
           "--fields=ID,post_name,post_status", "--format=json"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=45, check=False)
    if p.returncode:
        raise RuntimeError("wordpress_post_query_failed")
    result = json.loads(p.stdout)
    return result


def execute(home, enable=False):
    home = Path(home).expanduser().resolve()
    site = home / "mynewgear-system"
    approvals = read_approvals(site / "config" / "publish-approvals.json")
    config = json.loads((site / "config" / "common-runtime.json").read_text(encoding="utf-8"))
    state = site / "common-runtime-state"
    runtime = site / "common-releases" / "current" / "site_runtime.py"
    python = site / "common-releases" / "current" / "venv" / "bin" / "python"
    results = []
    if config.get("mode") != "active":
        return {"status": "not_active", "count": len(approvals), "results": []}
    for approval in approvals:
        sha = approval["sha256"]
        receipt = state / (sha + ".json")
        if not receipt.is_file() or receipt.is_symlink():
            results.append({"sha_prefix": sha[:12], "status": "receipt_missing"})
            continue
        item = json.loads(receipt.read_text(encoding="utf-8"))
        if item.get("id") != approval["post_id"]:
            results.append({"sha_prefix": sha[:12], "status": "receipt_post_mismatch"})
            continue
        post = cli_post(home, approval["post_id"])
        if post.get("ID") != approval["post_id"] or post.get("post_name") != approval["slug"]:
            results.append({"sha_prefix": sha[:12], "status": "wordpress_post_mismatch"})
            continue
        if post.get("post_status") == "publish":
            results.append({"sha_prefix": sha[:12], "status": "already_published"})
            continue
        if post.get("post_status") != "draft":
            results.append({"sha_prefix": sha[:12], "status": "not_draft"})
            continue
        if not enable:
            results.append({"sha_prefix": sha[:12], "status": "ready_dry_run", "post_id": approval["post_id"]})
            continue
        if not config.get("publish_enabled", False):
            results.append({"sha_prefix": sha[:12], "status": "publish_disabled"})
            continue
        if not runtime.is_file() or not python.is_file():
            results.append({"sha_prefix": sha[:12], "status": "runtime_missing"})
            continue
        # Existing runtime validates: state ownership, WordPress meta package SHA,
        # snapshot, publish capability; uses locking and writes sheet telemetry.
        p = subprocess.run([str(python), str(runtime), "mynewgear", "publish", "--sha", sha],
                           capture_output=True, text=True, timeout=240, check=False)
        after = cli_post(home, approval["post_id"])
        success = p.returncode == 0 and after.get("post_status") == "publish"
        results.append({"sha_prefix": sha[:12], "post_id": approval["post_id"],
                        "status": "published" if success else "publish_failed"})
    return {"checked_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "mode": "execute" if enable else "dry_run",
            "approved_count": len(approvals), "results": results}


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--home", default=str(Path.home()))
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    try:
        output = execute(a.home, a.execute)
        print(json.dumps(output, ensure_ascii=False))
        if a.execute and any(x.get("status") in ("publish_failed", "publish_disabled", "runtime_missing", "receipt_missing", "receipt_post_mismatch", "wordpress_post_mismatch", "not_draft") for x in output.get("results", [])):
            sys.exit(1)
    except Exception as e:
        print(json.dumps({"status": "error", "type": type(e).__name__}))
        sys.exit(1)

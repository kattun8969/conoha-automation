#!/usr/bin/env python3
"""Explicit-approval publishing for trunkroom and minna on ConoHa.

Default read-only. Only publishes a receipt named by owner-only approval file,
if the WordPress draft still matches its original package snapshot.
Never publishes unapproved posts, tests or modified WordPress drafts.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

DOMAINS = {"trunkroom": "trunkroom-navi.click", "minna": "kajiplus.info"}
SHA = re.compile(r"^[a-f0-9]{64}$")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
BLOCKED_IDS = {"minna": {452}, "trunkroom": set()}


def load_approvals(path, site):
    if not path.is_file():
        return []
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("approval_file_must_be_private")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("approval_schema_invalid")
    approvals = data.get("approvals")
    if not isinstance(approvals, list) or len(approvals) > 100:
        raise ValueError("approval_list_invalid")
    used = set()
    for item in approvals:
        if not isinstance(item, dict):
            raise ValueError("approval_item_invalid")
        sha, slug, post_id = item.get("sha256"), item.get("slug"), item.get("post_id")
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("approval_sha_invalid")
        if not isinstance(slug, str) or not SLUG.fullmatch(slug):
            raise ValueError("approval_slug_invalid")
        if type(post_id) is not int or post_id <= 0 or post_id in BLOCKED_IDS[site]:
            raise ValueError("approval_post_invalid")
        if "test" in slug or slug.startswith(("conoha-", "mng-preview-")):
            raise ValueError("test_slug_forbidden")
        if (sha, post_id) in used:
            raise ValueError("duplicate_approval")
        used.add((sha, post_id))
    return approvals


def wp_post(home, domain, post_id):
    cli = home / "automation-common/bin/wp-cli.phar"
    wp_dir = home / "public_html" / domain
    args = ["php", str(cli), "--path=" + str(wp_dir),
            "--skip-plugins", "--skip-themes", "post", "get", str(post_id),
            "--fields=ID,post_name,post_status", "--format=json"]
    cp = subprocess.run(args, capture_output=True, text=True, timeout=55)
    if cp.returncode:
        raise RuntimeError("wordpress_lookup_failed")
    return json.loads(cp.stdout)


def main(site, execute, home):
    home = home.expanduser().resolve()
    root = home / (site + "-system")
    config = json.loads((root / "config/common-runtime.json").read_text(encoding="utf-8"))
    if config.get("mode") != "active":
        raise ValueError("site_mode_not_active")
    approvals = load_approvals(root / "config/publish-approvals.json", site)
    runtime = root / "common-releases/current/site_runtime.py"
    python = root / "common-releases/current/venv/bin/python"
    state = root / "common-runtime-state"
    results = []
    for item in approvals:
        sha, post_id, slug = item["sha256"], item["post_id"], item["slug"]
        entry = {"post_id": post_id, "sha_prefix": sha[:12]}
        receipt_path = state / (sha + ".json")
        if receipt_path.is_symlink() or not receipt_path.is_file():
            entry["status"] = "receipt_missing"
        else:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            if receipt.get("id") != post_id or receipt.get("status") not in ("draft", "publish") or not isinstance(receipt.get("snapshot"), str):
                entry["status"] = "receipt_invalid"
            else:
                post = wp_post(home, DOMAINS[site], post_id)
                if post.get("ID") != post_id or post.get("post_name") != slug:
                    entry["status"] = "wordpress_post_mismatch"
                elif post.get("post_status") == "publish":
                    entry["status"] = "already_published"
                elif post.get("post_status") != "draft":
                    entry["status"] = "not_draft"
                elif not execute:
                    entry["status"] = "ready_dry_run"
                elif not config.get("publish_enabled", False):
                    entry["status"] = "publish_disabled"
                elif not runtime.is_file() or not python.is_file():
                    entry["status"] = "runtime_missing"
                else:
                    # Existing runtime acquires ConoHa locks and its WP publish
                    # rechecks _conoha_package_sha and complete draft snapshot.
                    cp = subprocess.run([str(python), str(runtime), site,
                                         "publish", "--sha", sha],
                                        capture_output=True, text=True, timeout=270)
                    after = wp_post(home, DOMAINS[site], post_id)
                    entry["status"] = ("published" if cp.returncode == 0 and
                                       after.get("post_status") == "publish" and
                                       after.get("post_name") == slug
                                       else "publish_failed")
        results.append(entry)
    return {"site": site, "checked_utc": datetime.now(timezone.utc).isoformat(),
            "mode": "execute" if execute else "dry_run",
            "approved_count": len(approvals), "results": results}


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("site", choices=tuple(DOMAINS))
    p.add_argument("--execute", action="store_true")
    p.add_argument("--home", type=Path, default=Path.home())
    a = p.parse_args()
    try:
        report = main(a.site, a.execute, a.home)
        print(json.dumps(report, ensure_ascii=False))
        if any(row["status"] in ("receipt_missing", "receipt_invalid",
            "wordpress_post_mismatch", "not_draft", "publish_disabled",
            "runtime_missing", "publish_failed") for row in report["results"]):
            sys.exit(1)
    except Exception as err:
        print(json.dumps({"site": a.site, "result": "error",
                          "reason": str(err) if re.fullmatch(r"[a-z_]+", str(err))
                          else type(err).__name__}))
        sys.exit(1)

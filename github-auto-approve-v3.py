#!/usr/bin/env python3
"""Auto-register explicit GitHub-intake publication decisions without SSH per article.

New drafts only. Work revisions must use separate review/update workflow.
A package opts in with manifest.publication.mode == "auto" and
manifest.publication.review == "passed". The manifest and body are part of
the immutable ZIP SHA used by the ConoHa receipt.
"""
import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import traceback

SITES = {"trunkroom": "trunkroom-navi.click", "minna": "kajiplus.info", "mynewgear": "mynewgear.cyou"}
SAFE_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SHA = re.compile(r"[a-f0-9]{64}")
BLOCK_IDS = {"trunkroom": set(), "minna": {452}, "mynewgear": {1435, 1436}}

def wp_post(home, site, post_id):
    base = home / "public_html" / SITES[site]
    cli = home / "automation-common/bin/wp-cli.phar"
    command = ["php", str(cli), "--path=" + str(base), "--skip-plugins",
               "--skip-themes", "post", "get", str(post_id),
               "--fields=ID,post_name,post_status", "--format=json"]
    p = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if p.returncode:
        raise RuntimeError("wp_lookup_failed")
    return json.loads(p.stdout)

def read_private_approvals(path):
    if not path.exists():
        return {"schema": 1, "approvals": []}
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("approval_file_permissions")
    obj = json.loads(path.read_text(encoding="utf-8"))
    if obj.get("schema") != 1 or not isinstance(obj.get("approvals"), list):
        raise ValueError("approval_file_schema")
    return obj

def write_private_approvals(path, obj):
    fd, tmp = tempfile.mkstemp(prefix=".publish-approvals-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(obj, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def run(site, execute, home):
    home = home.expanduser().resolve()
    root = home / (site + "-system")
    cfg = json.loads((root / "config/common-runtime.json").read_text(encoding="utf-8"))
    if cfg.get("mode") != "active":
        raise ValueError("site_not_active")
    runtime = root / "common-releases/current"
    sys.path.insert(0, str(runtime))
    from github_intake import GitHubInbox
    if not (root / "config/github-intake.token").is_file():
        raise ValueError("github_intake_not_configured")
    # Older trunkroom installs have GitHubInbox(token_file) while newer
    # multi-site releases accept GitHubInbox(token_file, site). Keep the
    # active ingest runtime unchanged, and adapt only the approval reader.
    parameters = inspect.signature(GitHubInbox).parameters
    token_file = root / "config/github-intake.token"
    if "site" in parameters:
        inbox = GitHubInbox(token_file, site)
    elif site == "trunkroom":
        inbox = GitHubInbox(token_file)
    else:
        raise RuntimeError("github_inbox_site_argument_not_supported")
    listing = inbox.packages()
    approved_path = root / "config/publish-approvals.json"
    doc = read_private_approvals(approved_path)
    entries = doc["approvals"]
    output = []
    new_count = 0
    for package_id, files in listing.items():
        # Read the manifest before heavy ZIP reconstruction to keep scans cheap.
        manifest = json.loads(inbox.blob(files["article.json"], 65536))
        if not isinstance(manifest, dict) or manifest.get("kind") not in (None, "article"):
            continue  # Legacy image-update packages are not new publishable posts.
        publication = manifest.get("publication")
        if not isinstance(publication, dict) or publication.get("mode") != "auto" or publication.get("review") != "passed":
            continue
        if manifest.get("schema") != 1 or manifest.get("site") != site or manifest.get("status") != "draft":
            output.append({"package": package_id, "status": "invalid_manifest"})
            continue
        slug = manifest.get("slug")
        if not isinstance(slug, str) or not SAFE_SLUG.fullmatch(slug) or len(slug) > 90 or "test" in slug or slug.startswith("conoha-"):
            output.append({"package": package_id, "status": "blocked_slug"})
            continue
        # Recreate exact immutable ZIP digest used by site's Github intake.
        sha = hashlib.sha256(inbox.ready_zip(files)).hexdigest()
        receipt_path = root / "common-runtime-state" / (sha + ".json")
        if not receipt_path.is_file() or receipt_path.is_symlink():
            # No publication if ingestion has not completed.
            output.append({"package": package_id, "status": "awaiting_ingest"})
            continue
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        post_id = receipt.get("id")
        if type(post_id) is not int or post_id <= 0 or post_id in BLOCK_IDS[site] or not isinstance(receipt.get("snapshot"), str) or receipt.get("status") not in ("draft", "publish"):
            output.append({"package": package_id, "status": "invalid_receipt"})
            continue
        wp = wp_post(home, site, post_id)
        if wp.get("ID") != post_id or wp.get("post_name") != slug or wp.get("post_status") not in ("draft", "publish"):
            output.append({"package": package_id, "status": "wordpress_mismatch"})
            continue
        new = {"sha256": sha, "post_id": post_id, "slug": slug}
        match = [item for item in entries if item.get("sha256") == sha or item.get("post_id") == post_id]
        if match:
            output.append({"package": package_id, "post_id": post_id,
                           "status": "already_approved" if match == [new] else "approval_conflict"})
            continue
        output.append({"package": package_id, "post_id": post_id,
                       "status": "approved" if execute else "ready_dry_run"})
        if execute:
            entries.append(new)
            new_count += 1
    if execute and new_count:
        write_private_approvals(approved_path, doc)
    return {"site": site, "mode": "execute" if execute else "dry_run",
            "new_approvals": new_count, "results": output}

if __name__ == "__main__":
    os.umask(0o077)
    a = argparse.ArgumentParser()
    a.add_argument("site", choices=tuple(SITES))
    a.add_argument("--execute", action="store_true")
    a.add_argument("--home", type=Path, default=Path.home())
    p = a.parse_args()
    try:
        result = run(p.site, p.execute, p.home)
        print(json.dumps(result, ensure_ascii=False))
        if any(item["status"] in ("invalid_manifest", "blocked_slug", "invalid_receipt",
                                   "wordpress_mismatch", "approval_conflict") for item in result["results"]):
            sys.exit(1)
    except Exception as exc:
        tb = traceback.extract_tb(exc.__traceback__)
        safe_frames = [{"file": Path(f.filename).name, "line": f.lineno, "function": f.name}
                       for f in tb]
        print(json.dumps({"site": p.site, "status": "error",
                          "reason": str(exc) if re.fullmatch("[a-z_]+", str(exc)) else type(exc).__name__,
                          "where": safe_frames[-3:], "diagnostic_version": 4}, ensure_ascii=False))
        sys.exit(1)

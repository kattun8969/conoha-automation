#!/usr/bin/env python3
"""Approve an existing unchanged ConoHa draft for scheduled publishing.

Explicit operator action; does not modify WordPress and does not publish.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

SITES = {"trunkroom": "trunkroom-navi.click", "minna": "kajiplus.info"}
SHA = re.compile(r"^[0-9a-f]{64}$")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def main(site, post_id, slug):
    if post_id <= 0 or (site == "minna" and post_id == 452):
        raise ValueError("test_or_invalid_post")
    if not SLUG.fullmatch(slug) or "test" in slug or slug.startswith("conoha-"):
        raise ValueError("test_or_invalid_slug")
    home = Path.home()
    root = home / (site + "-system")
    config = json.loads((root / "config/common-runtime.json").read_text(encoding="utf-8"))
    if config.get("mode") != "active":
        raise ValueError("site_not_active")
    cli = home / "automation-common/bin/wp-cli.phar"
    args = ["php", str(cli), "--path=" + str(home/"public_html"/SITES[site]),
            "--skip-plugins", "--skip-themes", "post", "get", str(post_id),
            "--fields=ID,post_title,post_name,post_status", "--format=json"]
    cp = subprocess.run(args, capture_output=True, text=True, timeout=55)
    if cp.returncode:
        raise ValueError("wordpress_lookup_failed")
    post = json.loads(cp.stdout)
    if post.get("ID") != post_id or post.get("post_name") != slug or post.get("post_status") != "draft":
        raise ValueError("draft_identity_mismatch")
    receipts = []
    for path in (root / "common-runtime-state").glob("*.json"):
        if not SHA.fullmatch(path.stem) or path.is_symlink():
            continue
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
            if obj.get("id") == post_id and obj.get("status") == "draft" and isinstance(obj.get("snapshot"), str):
                receipts.append(path.stem)
        except (OSError, ValueError):
            continue
    if len(receipts) != 1:
        raise ValueError("unique_receipt_not_found")
    sha = receipts[0]
    meta_args = ["php", str(cli), "--path=" + str(home/"public_html"/SITES[site]),
                 "--skip-plugins", "--skip-themes", "post", "meta", "get",
                 str(post_id), "_conoha_package_sha"]
    meta = subprocess.run(meta_args, capture_output=True, text=True, timeout=55)
    if meta.returncode or meta.stdout.strip() != sha:
        raise ValueError("wp_package_sha_mismatch")
    path = root / "config/publish-approvals.json"
    if path.is_symlink() or (path.is_file() and path.stat().st_mode & 0o077):
        raise ValueError("approval_file_permissions")
    if path.is_file():
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("schema") != 1 or not isinstance(doc.get("approvals"), list):
            raise ValueError("approval_file_schema")
    else:
        doc = {"schema": 1, "approvals": []}
    entries = doc["approvals"]
    matches = [item for item in entries if item.get("post_id") == post_id or item.get("sha256") == sha]
    new = {"sha256": sha, "post_id": post_id, "slug": slug}
    if matches and matches != [new]:
        raise ValueError("approval_conflict")
    if not matches:
        entries.append(new)
        fd, temp = tempfile.mkstemp(prefix=".publish-approvals-", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(doc, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temp, 0o600)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
    return {"site": site, "post_id": post_id, "slug": slug,
            "sha_prefix": sha[:12], "result": "approval_registered"}


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("site", choices=tuple(SITES))
    p.add_argument("post_id", type=int)
    p.add_argument("slug")
    args = p.parse_args()
    try:
        print(json.dumps(main(args.site, args.post_id, args.slug), ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"result": "error",
                          "reason": str(e) if re.fullmatch(r"[a-z_]+", str(e)) else type(e).__name__}))
        sys.exit(1)

#!/usr/bin/env python3
"""One-time owner-approved ConoHa WordPress publication of BOSS EX-4.

Default read-only verification. Add --execute to publish post 1440 only.
Uses existing trusted site_runtime.py with SHA/snapshot protection.
Never logs secrets. Restores publish_enabled to its prior value.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

POST_ID = 1440
SLUG = "boss-ex4-guide"
EXPECTED_TITLE_FRAGMENT = "BOSS EX-4"
SHA = re.compile(r"^[0-9a-f]{64}$")


def wp(home, *args):
    phar = home / "automation-common/bin/wp-cli.phar"
    root = home / "public_html/mynewgear.cyou"
    command = ["php", str(phar), "--path="+str(root), "--skip-plugins",
               "--skip-themes", *args]
    p = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError("wp_read_failed")
    return p.stdout.strip()


def replace_json(path, doc):
    if path.is_symlink():
        raise RuntimeError("config_symlink_forbidden")
    original_mode = path.stat().st_mode & 0o777
    tmp = path.with_name(path.name + ".publish-once-" + str(os.getpid()))
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(doc, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, original_mode & 0o700)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def main(execute):
    home = Path.home()
    site = home / "mynewgear-system"
    state = site / "common-runtime-state"
    cfg = site / "config/common-runtime.json"
    runtime = site / "common-releases/current/site_runtime.py"
    python = home / "automation-common/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
    config = json.loads(cfg.read_text(encoding="utf-8"))
    if config.get("mode") != "active" or not isinstance(config.get("wp_user_id"), int):
        raise RuntimeError("runtime_not_active_or_no_editor")
    if not runtime.is_file() or not python.is_file():
        raise RuntimeError("runtime_not_installed")
    post = json.loads(wp(home, "post", "get", str(POST_ID),
                         "--fields=ID,post_name,post_title,post_status", "--format=json"))
    if (post.get("ID") != POST_ID or post.get("post_name") != SLUG or
            EXPECTED_TITLE_FRAGMENT not in post.get("post_title", "")):
        raise RuntimeError("post_identity_mismatch")
    if post.get("post_status") == "publish":
        return {"post_id": POST_ID, "slug": SLUG, "result": "already_published"}
    if post.get("post_status") != "draft":
        raise RuntimeError("post_not_draft")
    content = wp(home, "post", "get", str(POST_ID), "--field=post_content")
    if len(content) < 1000 or "EX-4" not in content or "GX-1" not in content:
        raise RuntimeError("article_body_mismatch")
    matches = []
    for f in state.glob("*.json"):
        if not SHA.fullmatch(f.stem) or f.is_symlink():
            continue
        try:
            item = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if item.get("id") == POST_ID and item.get("status") == "draft":
            matches.append((f.stem, item))
    if len(matches) != 1:
        raise RuntimeError("expected_one_draft_receipt")
    sha, receipt = matches[0]
    post_meta = wp(home, "post", "meta", "get", str(POST_ID), "_conoha_package_sha")
    if post_meta != sha:
        raise RuntimeError("package_sha_mismatch")
    if not isinstance(receipt.get("snapshot"), str):
        raise RuntimeError("missing_snapshot")
    info = {"post_id": POST_ID, "slug": SLUG, "package_sha_prefix": sha[:12],
            "result": "ready_for_publish"}
    if not execute:
        return info
    # Owner-approved single-post action. Restore switch even if the runtime fails.
    before = cfg.read_bytes()
    if not config.get("publish_enabled"):
        switched = dict(config, publish_enabled=True)
        replace_json(cfg, switched)
    try:
        p = subprocess.run([str(python), str(runtime), "mynewgear", "publish",
                            "--sha", sha], capture_output=True, text=True, timeout=260)
    finally:
        if not config.get("publish_enabled"):
            # Restore original settings, not an indefinite activation.
            replace_json(cfg, json.loads(before))
    after = json.loads(wp(home, "post", "get", str(POST_ID),
                           "--fields=ID,post_name,post_status", "--format=json"))
    if p.returncode != 0 or after.get("post_status") != "publish" or after.get("post_name") != SLUG:
        raise RuntimeError("publish_failed_or_unverified")
    return {**info, "result": "published",
            "url": "https://mynewgear.cyou/" + SLUG}


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--execute", action="store_true",
                   help="Explicitly approve and publish only BOSS EX-4 post 1440")
    args = p.parse_args()
    try:
        print(json.dumps(main(args.execute), ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"result": "error", "reason": str(e) if str(e).isidentifier() or re.fullmatch(r"[a-z_]+",str(e)) else type(e).__name__}))
        sys.exit(1)

#!/usr/bin/env python3
"""Read-only ConoHa cron / WordPress publication diagnostic for mynewgear.cyou.

Run ON the ConoHa host (not inside GitHub Actions). No credentials required.
Never prints local configuration, tokens, cron command lines or WordPress content.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess

DOMAIN = "mynewgear.cyou"
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RUN_TIMEOUT = 30


def checked_run(args, limit=RUN_TIMEOUT):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=limit, check=False)
        return result.returncode, result.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 999, ""


def check(home, slug, wp_root=None, cron_text=None):
    home = Path(home).expanduser().resolve()
    if not SLUG_RE.fullmatch(slug):
        raise ValueError("invalid slug")
    common = home / "automation-common"
    site = home / "mynewgear-system"
    root = Path(wp_root).expanduser().resolve() if wp_root else home / "public_html" / DOMAIN
    result = {
        "site": DOMAIN,
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "slug": slug,
        "paths": {
            "common_exists": common.is_dir(),
            "mynewgear_system_exists": site.is_dir(),
            "site_config_exists": (site / "config").is_dir(),
            "site_app_exists": (site / "app").is_dir(),
            "wp_config_present": (root / "wp-config.php").is_file(),
            "wp_cli_present": (common / "bin" / "wp-cli.phar").is_file(),
        },
        "cron": {},
        "wordpress": {},
    }
    if cron_text is None:
        status, cron_text = checked_run(["crontab", "-l"], 10)
        result["cron"]["readable"] = status == 0
        if status != 0:
            cron_text = ""
    else:
        result["cron"]["readable"] = True
    # Never print command lines: they sometimes contain private tokens or paths.
    active = [x.strip() for x in cron_text.splitlines() if x.strip() and not x.lstrip().startswith("#")]
    relevant = [x for x in active if "mynewgear" in x.lower() or "automation-common" in x.lower()]
    result["cron"]["matching_entries"] = len(relevant)
    result["cron"]["mynewgear_entries"] = sum("mynewgear" in x.lower() for x in relevant)
    result["cron"]["references_ingest"] = any(re.search(r"ingest|intake|wordpress|publish", x, re.I) for x in relevant)
    result["cron"]["references_health_only"] = bool(relevant) and all(
        re.search(r"health|probe|poll|stage|report", x, re.I)
        and not re.search(r"ingest|intake|publish", x, re.I) for x in relevant
    )

    # Read-only WP-CLI operation, never prints site content, credentials or raw errors.
    if result["paths"]["wp_config_present"] and result["paths"]["wp_cli_present"]:
        cmd = ["php", str(common / "bin" / "wp-cli.phar"),
               "--path=" + str(root), "--skip-plugins", "--skip-themes",
               "post", "list", "--post_type=post", "--post_status=any",
               "--fields=ID,post_name,post_status", "--format=json"]
        code, output = checked_run(cmd)
        result["wordpress"]["wp_cli_query_ok"] = code == 0
        if code == 0:
            try:
                posts = json.loads(output)
                hits = [p for p in posts if p.get("post_name") == slug]
                result["wordpress"]["slug_matches"] = len(hits)
                result["wordpress"]["posts"] = [
                    {"id": p.get("ID"), "status": p.get("post_status")} for p in hits
                ]
            except (ValueError, TypeError):
                result["wordpress"]["wp_cli_query_ok"] = False
    else:
        result["wordpress"]["wp_cli_query_ok"] = False

    has_ingest = result["cron"]["references_ingest"]
    result["assessment"] = (
        "needs_cron_job_verification" if not has_ingest
        else "cron_reference_present_not_execution_proof"
    )
    if result["wordpress"].get("posts"):
        result["assessment"] += "_and_wp_post_found"
    result["note"] = (
        "This is a read-only diagnostic. Cron references and existing WP posts "
        "do not prove that cron created/published an article. Confirm ingest "
        "execution log and WordPress post ID/slug/status before reporting success."
    )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--slug", default="zoom-neurig-guide")
    parser.add_argument("--home", default=str(Path.home()))
    parser.add_argument("--wp-root", default=None)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(check(args.home, args.slug, args.wp_root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

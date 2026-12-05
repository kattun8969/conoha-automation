"""Reconcile private editorial jobs using the existing scheduled intake window."""

import fcntl
import json
from pathlib import Path
import subprocess
import sys

from work_tracking import WORK_COLUMNS, error_code


def run_editorial(site):
    from editorial_ledger import rows_from_log
    base = site.home / "automation-common"
    log = base / "logs" / (site.name + "-editorial-private.log")
    argv = [sys.executable, str(Path(__file__).with_name("mynewgear-editorial") / "mynewgear_editorial.py"),
            "--private-queue", "--site", site.name, "--execute"]
    with log.open("a", encoding="utf-8") as output:
        result = subprocess.run(argv, stdout=output, stderr=subprocess.STDOUT, check=False, timeout=600)
    with log.open(encoding="utf-8", errors="replace") as source:
        rows = rows_from_log(source, site.name)
    sites_lock = base / "locks" / "jobs.lock"
    with sites_lock.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        tab = "ConoHa work " + site.name
        marker = "conoha-work:v1:" + site.name
        for row in rows:
            site.store_row(row[0], row[1:], tab=tab, marker=marker, columns=WORK_COLUMNS)
        site.store_row("job:editorial", [json.dumps({"status": "ok" if not result.returncode else "error",
                                                   "rows": len(rows)})])


def after_intake(site):
    try:
        sys.path.insert(0, str(Path(__file__).with_name("mynewgear-editorial")))
        run_editorial(site)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"site": site.name, "task": "editorial", "error": error_code(exc)}))

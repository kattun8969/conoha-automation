"""Opt-in runner using private site configuration, Python standard library only."""
import argparse
import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

MODES = {"off": set(), "monitor": {"report"}, "maintenance": {"report", "update"}, "active": {"report", "update", "produce"}}

def run(config, task, preview=True, common=None):
    config = Path(config).resolve()
    settings = json.loads(config.read_text())
    mode = settings.get("mode", "off")
    if mode not in MODES:
        raise ValueError("unknown mode")
    if task not in MODES[mode]:
        return "disabled"
    job = settings["jobs"][task]
    if not isinstance(job, list) or not job or not all(isinstance(x, str) for x in job):
        raise ValueError("command must be an argument array")
    root = config.parent.parent.resolve()
    cwd = (root / settings.get("working_directory", "app")).resolve()
    if not cwd.is_relative_to(root):
        raise ValueError("working directory outside site")
    if not Path(job[0]).is_absolute():
        raise ValueError("absolute executable required")
    timeout = int(settings.get("timeout_seconds", 120))
    if not 1 <= timeout <= 900:
        raise ValueError("invalid timeout")
    if preview:
        return "preview"
    lock_dir = Path(common or Path.home() / "automation-common") / "locks"
    lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (lock_dir / "jobs.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "busy"
        logs = root / "logs"
        logs.mkdir(mode=0o700, exist_ok=True)
        with (logs / ("runner-" + datetime.date.today().isoformat() + ".log")).open("a") as output:
            output.write(datetime.datetime.now().isoformat() + " " + task + " start\n")
            output.flush()
            proc = subprocess.Popen(job, cwd=cwd, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                import signal
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                output.write("timeout\n")
                raise
            output.write("exit=" + str(code) + "\n")
        if code:
            raise RuntimeError("job failed; inspect local log")
    return "success"

def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("config")
    p.add_argument("task", choices=["report", "update", "produce"])
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    try:
        print(run(a.config, a.task, not a.execute))
    except Exception as e:
        print(type(e).__name__, file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

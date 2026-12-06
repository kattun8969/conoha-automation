"""Trusted local controller; install once, never self-update from the control branch."""
import base64
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import Request, build_opener, HTTPRedirectHandler

HOME = Path.home()
BASE = HOME / "automation-common"
SITES = {"trunkroom": "trunkroom-navi.click", "mynewgear": "mynewgear.cyou", "minna": "kajiplus.info"}
SHA = re.compile(r"[0-9a-f]{40}")
URL = "https://api.github.com/repos/kattun8969/conoha-intake/contents/releases.json?ref=runtime-control"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def validate(doc):
    if set(doc) != {"schema", "sites"} or doc["schema"] != 1 or set(doc["sites"]) != set(SITES):
        raise ValueError("invalid control manifest")
    for site, spec in doc["sites"].items():
        if (set(spec) != {"sha", "publish_enabled"} or
                not isinstance(spec["sha"], str) or not SHA.fullmatch(spec["sha"]) or
                type(spec["publish_enabled"]) is not bool or
                (site == "trunkroom" and spec["publish_enabled"])):
            raise ValueError("invalid site control")
    return doc["sites"]


def fetch():
    tokenfile = HOME / "minna-system/config/github-intake.token"
    if tokenfile.is_symlink() or tokenfile.stat().st_mode & 0o077:
        raise ValueError("invalid token permissions")
    token = tokenfile.read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{20,255}", token):
        raise ValueError("invalid token")
    req = Request(URL, headers={"Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    with build_opener(NoRedirect()).open(req, timeout=25) as response:
        raw = response.read(65537)
    if len(raw) > 65536:
        raise ValueError("oversize control response")
    data = json.loads(raw)
    if data.get("encoding") != "base64" or data.get("type") != "file":
        raise ValueError("invalid control file")
    content = base64.b64decode(data["content"].replace("\n", ""), validate=True)
    if hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest() != data["sha"]:
        raise ValueError("control hash mismatch")
    return validate(json.loads(content))


def launch(site, action, *args):
    return subprocess.run(["/bin/bash", str(BASE / "bin/conoha-release.sh"), site, action, *args],
                          timeout=600, check=False).returncode


def update(site, spec):
    root = HOME / (site + "-system")
    config = root / "config"
    pin = config / "common-release.sha"
    settings = config / "common-runtime.json"
    pause = BASE / ("PAUSE-" + SITES[site])
    journal = config / "control-transaction.json"
    blocked = config / "control-rejected.json"
    current = root / "common-releases/current"
    if journal.exists():
        # A prior process was interrupted. Restore before accepting new changes.
        previous = json.loads(journal.read_bytes())
        atomic(pin, previous["pin"].encode())
        atomic(settings, base64.b64decode(previous["settings"]))
        if launch(site, "sync"):
            raise RuntimeError("interrupted update rollback pending")
        journal.unlink()
        if previous["owns_pause"]:
            pause.unlink(missing_ok=True)
        print(site, "RECOVERED", flush=True)
    if (BASE / "PAUSE").exists() or pause.exists():
        print(site, "PAUSED", flush=True)
        return
    old_pin = pin.read_text()
    old_settings = settings.read_bytes()
    data = json.loads(old_settings)
    if old_pin.strip() == spec["sha"] and current.resolve().name == spec["sha"] and data.get("publish_enabled") is spec["publish_enabled"]:
        print(site, "UNCHANGED", flush=True)
        return
    if blocked.exists() and json.loads(blocked.read_text()) == spec:
        print(site, "REJECTED_SPEC_UNCHANGED", flush=True)
        return
    # Own pause only when it does not already exist. Normal scheduled jobs
    # honor this file; the launcher's per-site flock prevents overlapping WP writes.
    with pause.open("x") as out:
        out.write("runtime-control\n")
    try:
        atomic(journal, json.dumps({"pin": old_pin,
            "settings": base64.b64encode(old_settings).decode(), "owns_pause": True}).encode())
    except Exception:
        pause.unlink(missing_ok=True)
        raise
    try:
        atomic(pin, (spec["sha"] + "\n").encode())
        rc = launch(site, "sync")
        if rc:
            raise RuntimeError("sync failed")
        if current.resolve().name != spec["sha"] or launch(site, "run", "check"):
            raise RuntimeError("check failed")
        data["publish_enabled"] = spec["publish_enabled"]
        atomic(settings, (json.dumps(data, indent=2) + "\n").encode())
    except Exception:
        atomic(pin, old_pin.encode())
        atomic(settings, old_settings)
        if launch(site, "sync"):
            raise RuntimeError("rollback pending; pause retained")
        atomic(blocked, json.dumps(spec).encode())
        journal.unlink()
        pause.unlink(missing_ok=True)
        raise RuntimeError("update rejected and restored")
    journal.unlink()
    pause.unlink(missing_ok=True)
    blocked.unlink(missing_ok=True)
    print(site, "UPDATED", spec["sha"], "publish_enabled", spec["publish_enabled"], flush=True)


def main():
    os.umask(0o077)
    with (BASE / "locks/runtime-control.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 75
        print(datetime.datetime.now().astimezone().isoformat(), "CONTROL START", flush=True)
        try:
            specs = fetch()
        except Exception as e:
            print("CONTROL FETCH FAILED", type(e).__name__, flush=True)
            return 1
        failed = False
        for site, spec in specs.items():
            try:
                update(site, spec)
            except Exception as e:
                print(site, "CONTROL FAILED", type(e).__name__, flush=True)
                failed = True
        print("CONTROL COMPLETE" if not failed else "CONTROL INCOMPLETE", flush=True)
        return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

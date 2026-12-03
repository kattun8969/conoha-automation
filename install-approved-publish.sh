#!/usr/bin/env bash
# Explicit operator installation of restricted published-article cron jobs.
# Does NOT approve drafts. Test drafts remain drafts.
set -euo pipefail
umask 077
base="$HOME/automation-common"
py="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
gate="$base/bin/approved-publish-gate.py"
runner="$base/bin/approved-publish-cron.sh"
approver="$base/bin/approve-conoha-draft.py"
for f in "$py" "$gate" "$runner" "$approver"; do
  [ -f "$f" ] || { echo "Missing: $f" >&2; exit 1; }
done
mkdir -p "$base/locks" "$base/logs"
exec 8>"$base/locks/approved-publish-install.lock"
flock 8
for site in trunkroom minna; do
  "$py" "$gate" "$site" >/dev/null
done
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if ! crontab -l >"$tmp/old" 2>"$tmp/error"; then
  grep -q '^no crontab for ' "$tmp/error" || { cat "$tmp/error" >&2; exit 1; }
  : >"$tmp/old"
fi
cp "$tmp/old" "$tmp/new"
for site in trunkroom minna; do
  marker="# conoha-approved-publish-$site"
  if ! grep -Fq "$marker" "$tmp/new"; then
    printf '17,47 * * * * /bin/bash %s/bin/approved-publish-cron.sh %s %s\n' "$base" "$site" "$marker" >>"$tmp/new"
  fi
done
# Enable the existing protected publish interface only for the two named sites.
# The gate still requires an owner-only SHA+post_id+slug allowlist.
"$py" - <<'PY'
import json, os
from pathlib import Path
for name in ("trunkroom", "minna"):
    path = Path.home() / (name + "-system") / "config/common-runtime.json"
    if path.is_symlink():
        raise SystemExit("config_symlink")
    settings = json.loads(path.read_text())
    if settings.get("mode") != "active":
        raise SystemExit("not_active:" + name)
    if not settings.get("publish_enabled", False):
        fd = os.open(path.with_name(path.name + ".publish-enabled.tmp"),
                     os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        temp = path.with_name(path.name + ".publish-enabled.tmp")
        try:
            with os.fdopen(fd, "w") as f:
                settings["publish_enabled"] = True
                json.dump(settings, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
PY
backup="$base/logs/crontab-before-approved-publish-$(date +%Y%m%d%H%M%S).bak"
cp "$tmp/old" "$backup"
chmod 600 "$backup"
crontab "$tmp/new"
crontab -l >"$tmp/installed"
cmp "$tmp/new" "$tmp/installed"
echo "Approved-only publication cron installed for trunkroom/minna."
echo "Existing crontab saved: $backup"
for site in trunkroom minna; do
  "$py" "$gate" "$site"
done

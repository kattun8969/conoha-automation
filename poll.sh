#!/bin/bash
# Poll an approved release pointer; stage only, never activate production.
set -eu
umask 077
base="$HOME/automation-common"
py="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
mkdir -p "$base/locks" "$base/logs"
exec 8>"$base/locks/poll.lock"
flock -n 8 || exit 0
[ ! -e "$base/PAUSE" ] || { echo "paused"; exit 0; }
sha=$("$py" - <<'PY'
import urllib.request,re
url="https://raw.githubusercontent.com/kattun8969/conoha-automation/main/approved-release.txt"
with urllib.request.urlopen(url,timeout=20) as r:
    s=r.read(128).decode("ascii").strip()
if not re.fullmatch(r"[0-9a-f]{40}",s):
    raise ValueError("invalid release pointer")
print(s)
PY
)
if [ -f "$base/releases/$sha/runner.py" ] && [ -f "$base/releases/$sha/test_runner.py" ]; then
  echo "already staged: $sha"
  exit 0
fi
bash "$base/bin/stage.sh" "$sha"

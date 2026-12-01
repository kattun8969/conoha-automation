#!/bin/bash
# Stage and test a pinned public release. Never activate or modify cron.
set -eu
umask 077
sha="${1:?Pass an approved full commit SHA}"
case "$sha" in *[!0-9a-f]*|'') exit 2;; esac
[ "${#sha}" -eq 40 ] || exit 2
base="$HOME/automation-common"
py="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
[ -x "$py" ] || { echo "Managed Python missing"; exit 1; }
mkdir -p "$base/releases" "$base/locks"
exec 9>"$base/locks/stage.lock"
flock -n 9 || { echo "Another stage is running"; exit 1; }
tmp=$(mktemp -d "$base/releases/.stage.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
"$py" - "$sha" "$tmp" <<'PY'
import sys, urllib.request
from pathlib import Path
sha, target = sys.argv[1:]
for name in ("runner.py", "test_runner.py"):
    url = f"https://raw.githubusercontent.com/kattun8969/conoha-automation/{sha}/{name}"
    with urllib.request.urlopen(url, timeout=30) as response:
        data = response.read(1024*1024+1)
    if len(data)>1024*1024: raise ValueError("oversized file")
    (Path(target)/name).write_bytes(data)
PY
(cd "$tmp"; "$py" -m unittest -v test_runner)
if [ ! -e "$base/releases/$sha" ]; then
  mv "$tmp" "$base/releases/$sha"
else
  cmp "$tmp/runner.py" "$base/releases/$sha/runner.py"
  cmp "$tmp/test_runner.py" "$base/releases/$sha/test_runner.py"
fi
echo "STAGED: $sha"
echo "No production activation or cron changes."

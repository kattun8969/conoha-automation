#!/bin/bash
# Run this copied file on ConoHa after reviewing the approved commit.
set -euo pipefail
umask 077
sha="${1:?approved release Git SHA required}"
ga4="${2:?GA4 numeric property ID required}"
author="${3:?WordPress numeric user ID required}"
property="${4:-sc-domain:trunkroom-navi.click}"
[[ "$sha" =~ ^[a-f0-9]{40}$ && "$ga4" =~ ^[1-9][0-9]*$ && "$author" =~ ^[1-9][0-9]*$ ]]
case "$property" in
  sc-domain:trunkroom-navi.click|https://trunkroom-navi.click/) ;;
  *) exit 2;;
esac
base="$HOME/automation-common"
config="$HOME/trunkroom-system/config"
launcher="$base/bin/conoha-release.sh"
py="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
[[ -x "$py" && -d "$config" && -s "$config/google-service-account.json" ]]
mkdir -p "$base/bin" "$base/logs"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
url="https://raw.githubusercontent.com/kattun8969/conoha-automation/$sha/conoha-release.sh"
curl --proto '=https' --fail --silent --show-error --max-time 45 "$url" -o "$tmp/launcher"
bash -n "$tmp/launcher"
if [[ -e "$launcher" ]]; then
  cmp "$tmp/launcher" "$launcher"
else
  install -m 700 "$tmp/launcher" "$launcher"
fi
"$py" - "$config" "$sha" "$ga4" "$author" "$property" <<'PY'
import json
from pathlib import Path
import sys
config, sha, ga4, author, prop = sys.argv[1:]
folder = Path(config)
settings = {
    "mode": "active", "gsc_property": prop, "ga4_property": ga4,
    "wp_user_id": int(author), "batch_limit": 1,
    "publish_enabled": False, "github_reports": False,
}
for name, expected, parse, data in (
    ("common-runtime.json", settings, json.loads, json.dumps(settings, indent=2) + "\n"),
    ("common-release.sha", sha, str.strip, sha + "\n"),
):
    path = folder / name
    if path.exists():
        if parse(path.read_text()) != expected:
            raise SystemExit(f"Existing {name} differs. Resolve locally before first-live.")
    else:
        with path.open("x") as handle:
            handle.write(data)
PY
"$launcher" trunkroom sync
run() {
  local status=0
  "$launcher" trunkroom run "$@" || status=$?
  tail -n 2 "$base/logs/common-trunkroom-$(TZ=Asia/Tokyo date +%F).log"
  return "$status"
}
run check
run init-sheet
run ingest --expect-package-sha 48aab9d4ac55f1276b793f3a03add8b0bbda706dfddb73e7b3e4694b953324a8
run report
echo "First-live commands finished. Verify the Hasune draft and dedicated management tab."

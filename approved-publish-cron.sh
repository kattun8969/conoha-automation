#!/usr/bin/env bash
# Scheduled allowlist-gated publishing for trunkroom/minna only.
set -euo pipefail
umask 077
site="${1:?site required}"
case "$site" in trunkroom|minna) ;; *) exit 2;; esac
base="$HOME/automation-common"
[ ! -e "$base/PAUSE" ] || exit 0
case "$site" in trunkroom) domain="trunkroom-navi.click";; minna) domain="kajiplus.info";; esac
[ ! -e "$base/PAUSE-$domain" ] || exit 0
gate="$base/bin/approved-publish-gate.py"
py="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
[ -f "$gate" ] && [ -x "$py" ]
mkdir -p "$base/locks" "$base/logs"
exec 9>"$base/locks/approved-publish-$site.lock"
flock -n 9 || exit 0
day=$(TZ=Asia/Tokyo date +%F)
# A GitHub manifest with publication.mode=auto and review=passed grants
# approval only after the immutable ingested receipt matches the WP draft.
"$py" "$base/bin/github-auto-approve.py" "$site" --execute >>"$base/logs/common-$site-publish-$day.log" 2>&1
"$py" "$gate" "$site" --execute >>"$base/logs/common-$site-publish-$day.log" 2>&1

#!/usr/bin/env bash
# Safe publish-only runner for previously approved mynewgear draft receipts.
# Installation requires explicit owner action; do not add to cron automatically.
set -euo pipefail
umask 077
base="$HOME/automation-common"
pub="$base/bin/mynewgear_publish_gate.py"
py="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
logdir="$base/logs"
mkdir -p "$logdir" "$base/locks"
[ -f "$pub" ] || { echo "publish gate not installed"; exit 1; }
[ -x "$py" ] || { echo "Python not installed"; exit 1; }
[ ! -e "$base/PAUSE" ] || exit 0
[ ! -e "$base/PAUSE-mynewgear.cyou" ] || exit 0
exec 9>"$base/locks/mynewgear-publish-gate.lock"
flock -n 9 || exit 0
day=$(TZ=Asia/Tokyo date +%F)
# Avoid logging article content or credentials. Gate emits statuses, IDs, and SHA prefixes only.
"$py" "$base/bin/github-auto-approve.py" mynewgear --execute >> "$logdir/mynewgear-publish-$day.log" 2>&1
"$py" "$pub" --execute >> "$logdir/mynewgear-publish-$day.log" 2>&1

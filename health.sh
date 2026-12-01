#!/bin/bash
# Local read-only supervisor. No automatic execution of remote code.
set -eu
umask 077
base="$HOME/automation-common"
py="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
mkdir -p "$base/logs" "$base/locks"
exec 7>"$base/locks/jobs.lock"
flock -n 7 || exit 0
[ ! -e "$base/PAUSE" ] || exit 0
for domain in trunkroom-navi.click kajiplus.info mynewgear.cyou; do
  [ ! -e "$base/PAUSE-$domain" ] || continue
  "$py" "$base/bin/wp_probe.py" --phar "$base/bin/wp-cli.phar" "$domain" || echo "probe failed: $domain"
done

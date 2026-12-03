#!/bin/bash
# Add a named, isolated block only after a site has passed its first live test.
set -euo pipefail
umask 077
site="${1:?site required}"
case "$site" in trunkroom|mynewgear|minna) ;; *) exit 2;; esac
base="$HOME/automation-common"
launcher="$base/bin/conoha-release.sh"
[[ -x "$launcher" ]]
mkdir -p "$base/locks" "$base/logs"
exec 8>"$base/locks/common-cron.lock"
flock 8
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
base_regex='^no crontab for '
if ! crontab -l >"$tmp/before" 2>"$tmp/error"; then
  grep -qE "$base_regex" "$tmp/error" || { cat "$tmp/error" >&2; exit 1; }
fi
begin="# BEGIN conoha-common-$site"
end="# END conoha-common-$site"
if grep -Fxq "$begin" "$tmp/before" || grep -Fxq "$end" "$tmp/before"; then
  echo "Managed block already exists; inspect with crontab -l."
  exit 1
fi
cp "$tmp/before" "$tmp/after"
{
  printf '\n%s\n' "$begin"
  printf '4,34 * * * * /bin/bash "$HOME/automation-common/bin/conoha-release.sh" %s sync > "$HOME/automation-common/logs/common-%s-sync.log" 2>&1\n' "$site" "$site"
  printf '12,42 * * * * CONOHA_COMMON_CRON=1 /bin/bash "$HOME/automation-common/bin/conoha-release.sh" %s run ingest\n' "$site"
  printf '22 3 * * * CONOHA_COMMON_CRON=1 /bin/bash "$HOME/automation-common/bin/conoha-release.sh" %s run report\n' "$site"
  printf '%s\n' "$end"
} >> "$tmp/after"
# Save a private backup of the exact existing crontab.
backup=$(mktemp "$base/logs/crontab-before-common-$site.XXXXXXXX")
cp "$tmp/before" "$backup"
crontab "$tmp/after"
crontab -l >"$tmp/installed"
cmp "$tmp/after" "$tmp/installed"
echo "Installed $site cron block. Existing entries were copied from $backup."

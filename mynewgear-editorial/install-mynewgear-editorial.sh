#!/bin/bash
# Run once on ConoHa while signed in via the existing SSH account.
set -euo pipefail
umask 077
sha="${1:?Specify the full reviewed release commit SHA}"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]]
base="$HOME/automation-common"
site="$HOME/mynewgear-system"
root="$site/editorial-runtime"
python="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
[[ -f "$site/config/common-runtime.json" && -f "$base/bin/wp-cli.phar" && -x "$python" ]]
mkdir -p "$root" "$base/logs" "$base/locks"
exec 9>"$base/locks/mynewgear-editorial-install.lock"
flock 9
stage=$(mktemp -d "$root/.stage.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT

if [[ ! -f "$root/$sha/.verified" ]]; then
  git -C "$stage" init -q
  git -C "$stage" fetch --no-tags --depth=1 https://github.com/kattun8969/conoha-automation.git "$sha"
  [[ $(git -C "$stage" rev-parse FETCH_HEAD) == "$sha" ]]
  git -C "$stage" -c core.hooksPath=/dev/null checkout -q --detach "$sha"
  php -l "$stage/mynewgear-editorial/mynewgear_editorial.php"
  "$python" -m py_compile "$stage/mynewgear-editorial/mynewgear_editorial.py"
  touch "$stage/.verified"
  mv -T "$stage" "$root/$sha"
fi
# Keep the prior release available by SHA and leave all existing cron lines intact.
ln -s "$sha" "$root/.current.$$"
mv -Tf "$root/.current.$$" "$root/current"
mkdir -p "$stage"
if ! crontab -l >"$stage/original" 2>"$stage/error"; then
  grep -qi 'no crontab for' "$stage/error" || exit 1
fi
begin='# BEGIN conoha-mynewgear-editorial'
end='# END conoha-mynewgear-editorial'
cron='17,47 * * * * "$HOME/automation-common/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12" "$HOME/mynewgear-system/editorial-runtime/current/mynewgear-editorial/mynewgear_editorial.py" --execute >> "$HOME/automation-common/logs/mynewgear-editorial.log" 2>&1'
if grep -Fxq "$begin" "$stage/original" || grep -Fxq "$end" "$stage/original"; then
  [[ $(grep -Fxc "$begin" "$stage/original") == 1 && $(grep -Fxc "$end" "$stage/original") == 1 ]]
  grep -Fxq "$cron" "$stage/original"
else
  backup=$(mktemp "$base/logs/crontab-before-mynewgear-editorial.XXXXXXXX")
  cp "$stage/original" "$backup"
  { cat "$stage/original"; printf '\n%s\n%s\n%s\n' "$begin" "$cron" "$end"; } >"$stage/next"
  crontab "$stage/next"
fi
crontab -l >"$stage/installed"
grep -Fxq "$cron" "$stage/installed"
printf 'installed mynewgear editorial release %s\n' "$sha"
"$python" "$root/current/mynewgear-editorial/mynewgear_editorial.py" --execute

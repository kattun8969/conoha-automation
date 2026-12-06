#!/bin/bash
# Keep a trusted local copy of this launcher outside the release directory.
set -euo pipefail
umask 077
base="$HOME/automation-common"
site="${1:?site required}"
action="${2:?sync, rollback, or run required}"
case "$site" in trunkroom|mynewgear|minna) ;; *) exit 2;; esac
shift 2
site_root="$HOME/$site-system"
private="$site_root/config"
versions="$site_root/common-releases"
py="$base/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
mkdir -p "$versions" "$base/logs"
exec 9>"$versions/deploy.lock"
if ! flock -n 9; then
  echo "Another job is running for $site" >&2
  exit 75
fi

valid_sha() { [[ "$1" =~ ^[0-9a-f]{40}$ ]]; }
activate() {
  local version="$1" old=""
  [[ -f "$versions/$version/.verified" ]]
  if [[ -L "$versions/current" ]]; then old=$(readlink "$versions/current"); fi
  if [[ "$old" == "$version" ]]; then return; fi
  if [[ -n "$old" ]]; then
    valid_sha "$old"
    ln -s "$old" "$versions/.previous.$$"
    mv -Tf "$versions/.previous.$$" "$versions/previous"
  fi
  ln -s "$version" "$versions/.current.$$"
  mv -Tf "$versions/.current.$$" "$versions/current"
}
case "$action" in
  sync)
    version=$(<"$private/common-release.sha")
    valid_sha "$version"
    if [[ ! -f "$versions/$version/.verified" ]]; then
      tmp=$(mktemp -d "$versions/.stage.XXXXXXXX")
      trap 'rm -rf -- "$tmp"' EXIT
      git -C "$tmp" init -q
      git -C "$tmp" fetch --no-tags --depth=1 https://github.com/kattun8969/conoha-automation.git "$version"
      [[ $(git -C "$tmp" rev-parse FETCH_HEAD) == "$version" ]]
      git -C "$tmp" -c core.hooksPath=/dev/null checkout -q --detach "$version"
      "$py" -m venv "$tmp/venv"
      "$tmp/venv/bin/python" -m pip install --disable-pip-version-check -r "$tmp/requirements-conoha.txt"
      (
        cd "$tmp"
        "$tmp/venv/bin/python" -c 'from google.auth.transport.requests import Request'
        "$tmp/venv/bin/python" -m unittest -v
        php -l wordpress_job.php
      )
      touch "$tmp/.verified"
      mv -T "$tmp" "$versions/$version"
    fi
    activate "$version"
    printf 'activated %s %s\n' "$site" "$version"
    ;;
  rollback)
    old=$(readlink "$versions/previous")
    valid_sha "$old"
    [[ -f "$versions/$old/.verified" ]]
    # Pin the rollback so the next cron sync does not re-activate the failed release.
    printf '%s\n' "$old" > "$private/.common-release.$$.tmp"
    mv -Tf "$private/.common-release.$$.tmp" "$private/common-release.sha"
    activate "$old"
    printf 'rolled back %s %s\n' "$site" "$old"
    ;;
  run)
    # Migration hold: only explicitly read-only commands may enter this legacy launcher.
    case "${1:-}" in
      check|report) ;;
      *) printf 'governance_migration_hold: %s %s\n' "$site" "${1:-missing}" >&2; exit 77;;
    esac
    version=$(readlink "$versions/current")
    valid_sha "$version"
    [[ -f "$versions/$version/.verified" ]]
    day=$(TZ=Asia/Tokyo date +%F)
    log="$base/logs/common-$site-$day.log"
    find "$base/logs" -maxdepth 1 -type f -name "common-$site-????-??-??.log" -mtime +30 -delete
    cd "$versions/$version"
    set +e
    venv/bin/python site_runtime.py "$site" "$@" >> "$log" 2>&1
    status=$?
    printf '%s %s %s exit=%s\n' "$(date -Is)" "$site" "${1:-missing}" "$status" >> "$log"
    exit "$status"
    ;;
  *) exit 2;;
esac

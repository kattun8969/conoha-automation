#!/bin/bash
# Existing ConoHa scheduler entry point for one enabled private editorial queue.
set -eu
umask 077
site="${1:?site required}"
shift
case "$site" in mynewgear|trunkroom|minna) ;; *) exit 2 ;; esac
program="$(cd -- "$(dirname -- "$0")" && pwd)"
python="$HOME/$site-system/common-releases/current/venv/bin/python"
log="$HOME/automation-common/logs/$site-editorial-private.log"
rc=0
"$python" "$program/mynewgear_editorial.py" --private-queue --site "$site" --execute "$@" >>"$log" 2>&1 || rc=$?
"$python" "$program/editorial_ledger.py" --private-queue --site "$site" --apply >>"$log" 2>&1 || exit 1
exit "$rc"

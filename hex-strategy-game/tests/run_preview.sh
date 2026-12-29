#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export OFFLINE_TEST_ROOT="$root" HOME="$root" CFFIXED_USER_HOME="$root" XDG_DATA_HOME="$root"
"${GODOT:-godot}" --headless --quit-after 36000 --path . --log-file "$root/preview.log" res://tests/preview.tscn -- "$@"
if grep -Eq 'SCRIPT ERROR:|Thread .*destroyed|WorkerThreadPool.*error' "$root/preview.log"; then
    exit 1
fi
grep -q 'PASS preview' "$root/preview.log"
grep -q 'PASS rollback Default Offline AI Balanced Normal' "$root/preview.log"
grep -q 'PASS rollback Arena Handwritten Balanced' "$root/preview.log"

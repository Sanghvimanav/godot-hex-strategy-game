#!/usr/bin/env bash
# Keep both settings fixtures isolated from the player's user:// directory.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export OFFLINE_TEST_ROOT="$root" HOME="$root" CFFIXED_USER_HOME="$root" XDG_DATA_HOME="$root"
for mode in no-key dummy; do
    "${GODOT:-godot}" --headless --path . --log-file "$root/$mode.log" res://tests/offline_match.tscn -- "$mode"
    grep -q 'PASS: both local matches finished' "$root/$mode.log"
done

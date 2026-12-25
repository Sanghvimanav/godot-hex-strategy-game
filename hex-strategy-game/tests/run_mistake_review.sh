#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export OFFLINE_TEST_ROOT="$root" HOME="$root" CFFIXED_USER_HOME="$root" XDG_DATA_HOME="$root"
"${GODOT:-godot}" --headless --quit-after 2000 --path . --log-file "$root/test.log" res://tests/mistake_review.tscn
grep -q 'PASS: review after reveal' "$root/test.log"

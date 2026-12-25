#!/usr/bin/env bash
# Run from any checkout containing the original opponent and the local recordings.
set -euo pipefail
tools=$(cd "$(dirname "$0")" && pwd)
revision=4550cd3e1121f97703af5c39ebc172fd3b029780
godot=${GODOT:-godot}
mkdir "${1:?supply a new output directory}"
out=$(cd "$1" && pwd)
input=user://arena_playtests
if [[ $# -gt 1 ]]; then input=$(cd "$2" && pwd); fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git -C "$tools/../.." archive "$revision" hex-strategy-game | tar -x -C "$tmp"
project="$tmp/hex-strategy-game"
cp "$tools/../src/simulation/"{distinct_threats,damage_footprint}.gd "$project/src/simulation/"
cp "$tools"/{human_playtest_benchmark.gd,human_playtest_benchmark.tscn,known_datasets.json} "$project/tools/"
"$godot" --headless --path "$project" --log-file "$tmp/import.log" --import > "$tmp/import.stdout"
"$godot" --headless --path "$project" --log-file "$tmp/run.log" res://tools/human_playtest_benchmark.tscn -- "$input" "$out" "$revision"
test -s "$out/manifest.json"

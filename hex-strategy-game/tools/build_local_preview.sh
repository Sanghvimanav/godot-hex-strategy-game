#!/usr/bin/env bash
# macOS only. Export committed runtime files into a new directory.
set -euo pipefail
cd "$(dirname "$0")/.."
name="Sentinel Local Review"
identifier=local.sentinel.review
version=1.0
archive=""
if [[ ${1:-} == --release ]]; then
    shift
    name="Hex Strategy Game"
    identifier=com.sanghvimanav.hexstrategygame
    version=1.0.0
    archive="Hex-Strategy-Game-$version-macOS.zip"
fi
[[ $# == 1 ]] || { echo "Usage: $0 [--release] /new/output/directory" >&2; exit 1; }
output=$1
[[ "$output" = /* ]] || { echo "Use an absolute output path" >&2; exit 1; }
godot=${GODOT:-/Applications/Godot.app/Contents/MacOS/Godot}
template="$HOME/Library/Application Support/Godot/export_templates/4.6.stable/macos.zip"
[[ -x "$godot" && -f "$template" ]] || { echo "Install Godot 4.6 stable and its macOS template" >&2; exit 1; }
revision=$(git rev-parse HEAD)
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
project="$root/project"
mkdir "$project"
git -C .. archive "$revision:hex-strategy-game" project.godot icon.svg icon.svg.import src tools/vanguard_depth.gd tools/vanguard_strength.gd | tar -xf - -C "$project"
cd "$project"
find src -type f ! \( -name '*.gd' -o -name '*.uid' -o -name '*.tscn' -o -name '*.tres' -o -name '*.import' -o -name '*.png' -o -name '*.svg' \) -delete
rm -rf src/maps/test
# Keep the preview's user:// (including LLM settings) separate from the game.
sed -i '' "s|^config/name=.*|config/name=\"$name\"|" project.godot
cat > export_presets.cfg <<PRESET
[preset.0]
name="Local"
platform="macOS"
runnable=true
export_filter="all_resources"
include_filter=""
exclude_filter=""

[preset.0.options]
custom_template/release="$template"
binary_format/architecture="universal"
application/bundle_identifier="$identifier"
application/short_version="$version"
application/version="$version"
codesign/codesign=1
notarization/notarization=0
PRESET
run() {
    local log="$root/$1.log"
    shift
    if ! env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME="$root" CFFIXED_USER_HOME="$root" XDG_DATA_HOME="$root" "$@" >"$log" 2>&1 ||
        # Isolated macOS homes can lack system CA access. No TLS is needed here.
        awk '/^ERROR: Condition "ret != noErr" is true/ {
                if (getline > 0 && /at: get_system_ca_certificates /) next
                bad=1
             }
             /ERROR:|Parse Error:/ {bad=1}
             END {exit !bad}' "$log"; then
        grep -A3 'ERROR:' "$log" >&2 || true
        tail -20 "$log" >&2
        exit 1
    fi
}
run version "$godot" --version
grep -q '^4\.6\.stable\.' "$root/version.log"
run import "$godot" --headless --import
app="$root/$name.app"
run export "$godot" --headless --export-release Local "$app"
cd "$root"
if [[ -n "$archive" ]]; then
    # Verify and launch the actual distributed copy, with no Finder metadata.
    ditto -c -k --norsrc --keepParent "$app" "$archive"
    ditto -x -k "$archive" unpacked
    app="$root/unpacked/$name.app"
    plist="$app/Contents/Info.plist"
    [[ $(plutil -extract CFBundleName raw "$plist") == "$name" ]]
    [[ $(plutil -extract CFBundleIdentifier raw "$plist") == "$identifier" ]]
    [[ $(plutil -extract CFBundleShortVersionString raw "$plist") == "$version" ]]
    [[ $(plutil -extract CFBundleVersion raw "$plist") == "$version" ]]
    lipo "$app/Contents/MacOS/$name" -verify_arch arm64 x86_64
    codesign -dv "$app" 2>&1 | grep '^Signature=adhoc$'
fi
codesign --verify --deep --strict "$app"
run launch "$app/Contents/MacOS/$name" --headless --quit-after 5
grep -q 'Godot Engine v4.6.stable' "$root/launch.log"
# Release templates disallow scene path overrides. Open the packaged
# resources with the matching editor executable, outside the source tree.
for scene in scenario_picker arena_playtest_picker battle; do
    run "$scene" "$godot" --headless --verbose --quit-after 6 \
        --main-pack "$app/Contents/Resources/$name.pck" "res://src/battle/$scene.tscn"
    grep -q -- "-$scene.scn" "$root/$scene.log"
done
mkdir -m 700 "$output"
mv "$app" "$output/"
echo "$revision" > "$output/REVISION"
if [[ -n "$archive" ]]; then
    mv "$archive" "$output/"
    shasum -a 256 "$output/$archive"
fi
echo "Verified $name at $output ($revision)"

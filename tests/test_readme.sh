#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"
. "$(dirname "$0")/readme.sh"

readme="$root/README.md"
manifest="$plugin/.claude-plugin/plugin.json"

begin_case "the status line picture is the renderer's output for the auto-400k fixture with a nudge point"
picture=$(awk '/^```text$/ { open = 1; next } open && /^```/ { exit } open { print }' "$readme")
mkdir -p "$CFG/live-state"
printf '300000\n' > "$CFG/live-state/$(jq -r .session_id "$fixtures/statusline/auto-400k.json").nudge-at"
at() {
  env -i HOME="$H" PATH="$PATH" LANG=C.UTF-8 TZ=UTC0 KEEL_STATUSLINE_NOW=1762000000 COLUMNS="$1" \
    /bin/bash "$renderer" < "$fixtures/statusline/auto-400k.json" | strip_ansi
}
wide=$(at 140)
medium=$(at 90)
narrow=$(at 60)
assert_eq "$picture" "$wide
$medium
$narrow" "the README picture"
assert_eq "$(printf '%s\n' "$wide" | python3 -c 'import sys; print(sys.stdin.buffer.read().decode("utf-8").split("\n")[1][4:14])')" \
  "██▌░░░░│░░" "the wide picture's context bar holds the tick"
assert_contains "$(printf '%s\n' "$medium" | sed -n 2p)" " nudge 300k │"

begin_case "the minimum Claude Code version is the one setup checks"
min=$(sed -n 's/^KEEL_MIN_CLAUDE="\(.*\)"$/\1/p' "$keel_bin")
[ -n "$min" ] || fail "scripts/keel has no KEEL_MIN_CLAUDE"
grep -q "^- Claude Code \*\*$min or later\*\*" "$readme" || fail "the README does not state Claude Code $min as the minimum"

begin_case "the README names the plugin's version"
version=$(jq -r .version "$manifest")
grep -q "^Version $version: " "$readme" || fail "the README does not say Version $version"

begin_case "the options table lists each plugin option with its default"
rows=$(readme_section "$readme" "Switch parts on and off" | sed -n 's/^| `\([a-z_]*\)` | \([a-z]*\) |.*/\1=\2/p' | LC_ALL=C sort | tr '\n' ' ')
want=$(jq -r '.userConfig | to_entries[] | "\(.key)=\(if .value.default == true then "on" elif .value.default == false then "off" else "empty" end)"' "$manifest" \
  | LC_ALL=C sort | tr '\n' ' ')
assert_eq "$rows" "$want" "options in the README"

begin_case "the README names every example pin"
for f in "$plugin"/examples/pins/*.md; do
  name=${f##*/}
  grep -q "\`${name%.md}\`" "$readme" || fail "the README does not name the example pin ${name%.md}"
done

begin_case "every relative link in the README leads to a file in the repository"
links=$(grep -o '](\([^)#]*\))' "$readme" | sed 's/^](//; s/)$//' | grep -v '^https\?://')
[ -n "$links" ] || fail "no relative links found"
for link in $links; do
  [ -e "$root/$link" ] || fail "README link $link does not exist"
done

finish

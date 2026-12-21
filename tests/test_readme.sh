#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"
. "$(dirname "$0")/readme.sh"

readme="$root/README.md"
install_doc="$root/docs/install.md"
changes_doc="$root/docs/what-it-changes.md"
manifest="$plugin/.claude-plugin/plugin.json"

begin_case "the status line pictures are the renderer's output for the auto-400k fixture with a nudge point"
picture_in() {
  awk '/^```text$/ { open = 1; next } open && /^```/ { exit } open { print }' "$1"
}
mkdir -p "$CFG/live-state"
printf '300000\n' > "$CFG/live-state/$(jq -r .session_id "$fixtures/statusline/auto-400k.json").nudge-at"
at() {
  env -i HOME="$H" PATH="$PATH" LANG=C.UTF-8 TZ=UTC0 KEEL_STATUSLINE_NOW=1762000000 COLUMNS="$1" \
    /bin/bash "$renderer" < "$fixtures/statusline/auto-400k.json" | strip_ansi
}
wide=$(at 140)
medium=$(at 90)
narrow=$(at 60)
assert_eq "$(picture_in "$readme")" "$wide" "the README picture"
assert_eq "$(picture_in "$root/docs/status-line.md")" "$wide
$medium
$narrow" "the picture in docs/status-line.md"
assert_eq "$(printf '%s\n' "$wide" | python3 -c 'import sys; print(sys.stdin.buffer.read().decode("utf-8").split("\n")[1][4:14])')" \
  "██▌░░░░│░░" "the wide picture's context bar holds the tick"
assert_contains "$(printf '%s\n' "$medium" | sed -n 2p)" " nudge 300k │"

begin_case "the minimum Claude Code version is the one setup checks"
min=$(sed -n 's/^KEEL_MIN_CLAUDE="\(.*\)"$/\1/p' "$keel_bin")
[ -n "$min" ] || fail "scripts/keel has no KEEL_MIN_CLAUDE"
grep -q "^- Claude Code \*\*$min or later\*\*" "$install_doc" || fail "docs/install.md does not state Claude Code $min as the minimum"
grep -qF "Claude Code $min or later" "$readme" || fail "the README does not state Claude Code $min as the minimum"

begin_case "the install page names the plugin's version"
version=$(jq -r .version "$manifest")
grep -q "^Version $version: " "$install_doc" || fail "docs/install.md does not say Version $version"

begin_case "the options table lists each plugin option with its default"
rows=$(readme_section "$changes_doc" "Switch parts on and off" | sed -n 's/^| `\([a-z_]*\)` | \([a-z]*\) |.*/\1=\2/p' | LC_ALL=C sort | tr '\n' ' ')
want=$(jq -r '.userConfig | to_entries[] | "\(.key)=\(if .value.default == true then "on" elif .value.default == false then "off" else "empty" end)"' "$manifest" \
  | LC_ALL=C sort | tr '\n' ' ')
assert_eq "$rows" "$want" "options in docs/what-it-changes.md"

begin_case "docs/what-it-changes.md names every example pin"
for f in "$plugin"/examples/pins/*.md; do
  name=${f##*/}
  grep -q "\`${name%.md}\`" "$changes_doc" || fail "docs/what-it-changes.md does not name the example pin ${name%.md}"
done

begin_case "the README is at most 30 lines"
lines=$(wc -l < "$readme" | tr -d ' ')
[ "$lines" -le 30 ] || fail "README.md has $lines lines; move the detail to a page in docs/"

begin_case "the install page has the README's install command"
install_line=$(readme_sh_block "$readme" Install 1)
[ -n "$install_line" ] || fail "README.md has no sh block under '## Install'"
assert_eq "$(readme_sh_block "$install_doc" Install 1)" "$install_line" "the install command in docs/install.md"

relative_links() {
  grep -o ']([^)]*)' "$1" | sed 's/^](//; s/)$//' | grep -v '^https*://'
}

heading_anchors() {
  sed -n 's/^##* //p' "$1" | LC_ALL=C tr '[:upper:]' '[:lower:]' | LC_ALL=C sed 's/[^a-z0-9 _-]//g; s/ /-/g'
}

begin_case "the README links to what keel changes and how to remove it"
links=$(relative_links "$readme")
[ -n "$links" ] || fail "no relative links found"
for page in docs/what-it-changes.md docs/remove.md; do
  printf '%s\n' "$links" | grep -qxF "$page" || fail "the README does not link to $page"
done

begin_case "every relative link in the README and docs leads to a file and heading in the repository"
for doc in "$readme" "$root"/docs/*.md; do
  for link in $(relative_links "$doc"); do
    target=${link%%#*}
    if [ -n "$target" ]; then target="$(dirname "$doc")/$target"; else target=$doc; fi
    if [ ! -e "$target" ]; then
      fail "${doc#"$root"/}: link $link does not exist"
      continue
    fi
    case $link in
      *'#'*) heading_anchors "$target" | grep -qxF -- "${link#*#}" || fail "${doc#"$root"/}: link $link names no heading" ;;
    esac
  done
done

finish

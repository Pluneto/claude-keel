#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

now=1762000000
red=$(printf '\033[31m')
yellow=$(printf '\033[33m')
reset=$(printf '\033[0m')

render() {
  local cols=$1 args=()
  [ -n "$cols" ] && args=(COLUMNS="$cols")
  printf '%s' "$2" | env -i HOME="$H" PATH="$PATH" LANG=C.UTF-8 TZ=UTC0 KEEL_STATUSLINE_NOW="$now" \
    ${args[@]+"${args[@]}"} ${extra_env[@]+"${extra_env[@]}"} /bin/bash "$renderer"
}

plain() {
  render "$@" | strip_ansi
}

fixture() {
  sed "s|__HOME__|$H|g" "$fixtures/statusline/$1.json"
}

fixture_git() {
  env -i HOME="$H" PATH="$PATH" GIT_CONFIG_NOSYSTEM=1 \
    git -c init.defaultBranch=main -c core.hooksPath=/dev/null \
    -c user.name=keel-test -c user.email=keel-test@example.invalid "$@"
}

new_repo() {
  fixture_git init -q "$1"
  : > "$1/README"
  fixture_git -C "$1" add README
  fixture_git -C "$1" commit -q -m init
}

sandbox() {
  new_repo "$H/code/lantern"
  mkdir -p "$H/work/misc/notes"
}

segment() {
  sed -n 2p | awk -F '│' -v n="$1" '{ print $n }'
}

padded() {
  printf '%s' "$3" | env -i HOME="$H" PATH="$PATH" LANG=C.UTF-8 TZ=UTC0 KEEL_STATUSLINE_NOW="$now" \
    COLUMNS="$1" /bin/bash "$renderer" "$2" | strip_ansi
}

begin_case "a padding argument takes twice its value off the width"
sandbox
input=$(fixture normal)
[ "$(plain 102 "$input")" != "$(plain 98 "$input")" ] || fail "102 and 98 columns render alike, so this case proves nothing"
assert_eq "$(padded 102 2 "$input")" "$(plain 98 "$input")" "padding 2"
assert_eq "$(padded 102 0 "$input")" "$(plain 102 "$input")" "padding 0"
assert_eq "$(padded 102 002 "$input")" "$(plain 98 "$input")" "padding with leading zeros"
for value in "" -1 1.5 x 99999; do
  assert_eq "$(padded 102 "$value" "$input")" "$(plain 102 "$input")" "padding '$value'"
done

begin_case "every fixture renders its expected two lines"
sandbox
n=0
for want_file in "$fixtures"/statusline/*.expected; do
  name=${want_file##*/}
  name=${name%.expected}
  cols=""
  [ -f "$fixtures/statusline/$name.columns" ] && cols=$(cat "$fixtures/statusline/$name.columns")
  got=$(plain "$cols" "$(fixture "$name")")
  want=$(cat "$want_file")
  [ "$got" = "$want" ] || fail "$name: got
$got
expected
$want"
  n=$((n + 1))
done
[ "$n" -ge 8 ] || fail "only $n expected files found"

begin_case "colours carry meaning: only warnings are coloured"
sandbox
out=$(render "" "$(fixture expired)")
assert_not_contains "$out" "$red"
assert_not_contains "$out" "$yellow"
out=$(render "" "$(fixture normal)" | head -n 1)
assert_not_contains "$out" "$red"
assert_not_contains "$out" "$yellow"
out=$(render "" "$(fixture near-limit)")
assert_contains "$out" "${red}████████▊"
assert_contains "$out" "${red}▊"
assert_contains "$out" "${yellow}██${reset}"
out=$(render "" "$(fixture no-effort-no-repo)")
assert_contains "$out" "${yellow}███████▏"
for pct in 69 70 84 85; do
  out=$(render "" "$(fixture normal | jq -c --argjson p "$pct" '.context_window.used_percentage = $p')" | segment 1)
  case $pct in
    69) assert_not_contains "$out" "$yellow" ; assert_not_contains "$out" "$red" ;;
    70|84) assert_contains "$out" "${yellow}$pct%" ;;
    85) assert_contains "$out" "${red}$pct%" ;;
  esac
done
for used in 75 75.6 90 90.6; do
  out=$(render "" "$(fixture normal | jq -c --argjson u "$used" '.rate_limits.five_hour.used_percentage = $u')" | segment 2)
  case $used in
    75) assert_not_contains "$out" "$yellow" ; assert_not_contains "$out" "$red" ;;
    75.6) assert_contains "$out" "${yellow}24%" ;;
    90) assert_contains "$out" "${yellow}10%" ;;
    90.6) assert_contains "$out" "${red}9%" ;;
  esac
done

begin_case "a limit window whose reset time has passed, is now, is missing or is null shows a dash, never a stale percent"
sandbox
for window in five_hour seven_day; do
  case $window in
    five_hour) label="5h" compact="5h" ;;
    seven_day) label="week" compact="wk" ;;
  esac
  for variant in past now missing null; do
    in=$(fixture normal | jq -c --arg w "$window" --arg v "$variant" --argjson now "$now" '
      .rate_limits.five_hour.used_percentage = 35 | .rate_limits.seven_day.used_percentage = 50
      | .rate_limits[$w].used_percentage = 100
      | if $v == "past" then .rate_limits[$w].resets_at = $now - 60
        elif $v == "now" then .rate_limits[$w].resets_at = $now
        elif $v == "missing" then del(.rate_limits[$w].resets_at)
        else .rate_limits[$w].resets_at = null end')
    raw=$(render "" "$in")
    out=$(printf '%s\n' "$raw" | strip_ansi | sed -n 2p)
    assert_contains "$out" "$label ░░░░░░░░░░ –" "$window $variant"
    assert_not_contains "$out" "100%"
    assert_not_contains "$out" " 0%"
    assert_not_contains "$raw" "$red"
    assert_not_contains "$raw" "$yellow"
    if [ "$window" = five_hour ]; then
      assert_contains "$out" "week █████░░░░░ 50% left ↻ Thu 09:00"
    else
      assert_contains "$out" "5h ██████▌░░░ 65% left ↻ 2h14m"
    fi
    out=$(plain 40 "$in" | sed -n 2p)
    case $out in
      *"$compact –"*) ;;
      *) fail "$window $variant at 40 columns: got '$out'" ;;
    esac
  done
done
in=$(fixture normal | jq -c --argjson now "$now" '.rate_limits.five_hour.resets_at = $now + 1')
assert_contains "$(plain "" "$in" | sed -n 2p)" "5h ██████▌░░░ 65% left ↻ <1m"

begin_case "without rate_limits both meters show a dash"
sandbox
in=$(fixture normal | jq -c 'del(.rate_limits)')
assert_eq "$(plain "" "$in" | sed -n 2p)" "ctx ███▊░░░░░░ 38% 380k/1M │ 5h ░░░░░░░░░░ – │ week ░░░░░░░░░░ –"
assert_eq "$(plain 60 "$in" | sed -n 2p)" "ctx 38% 380k/1M │ 5h – │ week –"
assert_eq "$(plain 30 "$in" | sed -n 2p)" "ctx 38% │ 5h – │ wk –"

begin_case "the week reset is local time in TZ, with English day names in any locale"
sandbox
extra_env=(TZ=KEEL-5:30 LANG=de_DE.UTF-8 LC_ALL=de_DE.UTF-8 LC_TIME=fr_FR.UTF-8)
assert_contains "$(plain "" "$(fixture normal)" | sed -n 2p)" "week ██▏░░░░░░░ 21% left ↻ Thu 14:30"
extra_env=(TZ=KEEL+10)
assert_contains "$(plain "" "$(fixture normal)" | sed -n 2p)" "week ██▏░░░░░░░ 21% left ↻ Wed 23:00"
assert_contains "$(plain "" "$(fixture normal)" | sed -n 2p)" "5h ██████▌░░░ 65% left ↻ 2h14m"

begin_case "widths are counted in characters, also in the C locale"
sandbox
for locale in C.UTF-8 C POSIX; do
  extra_env=(LANG="$locale" LC_ALL="$locale")
  assert_eq "$(plain 102 "$(fixture normal)")" "$(cat "$fixtures/statusline/normal.expected")" "bars at 102 columns in $locale"
  assert_eq "$(plain 101 "$(fixture normal)" | sed -n 2p)" "ctx 38% 380k/1M │ 5h 65% left ↻ 2h14m │ week 21% left ↻ Thu 09:00" "plain at 101 columns in $locale"
  assert_eq "$(plain 45 "$(fixture normal)" | sed -n 1p)" "Opus 5.5 · high · ~/code/lantern · ⎇ main" "line 1 at 45 columns in $locale"
  assert_eq "$(plain 44 "$(fixture normal)" | sed -n 1p)" "Opus 5.5 · high · lantern · ⎇ main" "line 1 at 44 columns in $locale"
done
extra_env=()
unset_lang=$(printf '%s' "$(fixture normal)" | env -i HOME="$H" PATH="$PATH" TZ=UTC0 KEEL_STATUSLINE_NOW="$now" COLUMNS=102 \
  /bin/bash "$renderer" | strip_ansi)
assert_eq "$unset_lang" "$(cat "$fixtures/statusline/normal.expected")" "no locale variables at all"

begin_case "an unset, empty or odd COLUMNS renders the widest tier"
sandbox
for cols in "" "abc" "-5" "0"; do
  assert_eq "$(plain "$cols" "$(fixture normal)")" "$(cat "$fixtures/statusline/normal.expected")" "COLUMNS='$cols'"
done

begin_case "the model name comes from the model id, then the display name, then Claude"
for pair in \
  '{"id":"claude-opus-5-5[1m]","display_name":"Opus"}=Opus 5.5' \
  '{"id":"claude-haiku-4-5-20251001","display_name":"Haiku"}=Haiku 4.5' \
  '{"id":"claude-fable-5-2"}=Fable 5.2' \
  '{"id":"claude-opus-4-1@20250805"}=Opus 4.1' \
  '{"id":"claude-3-5-sonnet-20241022","display_name":"Old Sonnet"}=Old Sonnet' \
  '{"display_name":"Custom"}=Custom' \
  '{"id":42,"display_name":"Odd"}=Odd' \
  '{"id":"","display_name":""}=Claude' \
  '{}=Claude'; do
  model=${pair%%=*}
  want=${pair#*=}
  in=$(jq -c -n --argjson m "$model" '{model: $m}')
  assert_eq "$(plain "" "$in" | sed -n 1p)" "$want" "model $model"
done
assert_eq "$(plain "" '{"context_window":{}}' | sed -n 1p)" "Claude" "no model at all"

begin_case "the path shows the last two folders, under the home folder as ~"
mkdir -p "$H/a/b/c"
for pair in "$H=~" "$H/a=~/a" "$H/a/b=~/a/b" "$H/a/b/c=~/…/b/c" "/=/" "/srv=/srv" "/srv/x/y/z=/…/y/z" "rel/x=rel/x"; do
  dir=${pair%%=*}
  want=${pair#*=}
  in=$(jq -c -n --arg d "$dir" '{model: {id: "claude-opus-5-5"}, cwd: $d}')
  assert_eq "$(plain "" "$in" | sed -n 1p)" "Opus 5.5 · $want" "folder $dir"
done
in=$(jq -c -n --arg d "$H/a/b/c" '{model: {id: "claude-opus-5-5"}, cwd: "/elsewhere", workspace: {current_dir: $d}}')
assert_eq "$(plain "" "$in" | sed -n 1p)" "Opus 5.5 · ~/…/b/c" "workspace.current_dir wins over cwd"

begin_case "keel's fixtures in the new look: worktree name next to the branch, in three widths"
in=$(fixture worktree)
assert_eq "$(plain "" "$in")" "Opus 5.5 · high · /…/worktrees/feature-x · ⎇ worktree-feature-x (wt feature-x)
ctx ████▎░░░░░ 42% 84k/200k │ 5h ███████▊░░ 77% left ↻ 2h10m │ week █████▉░░░░ 59% left ↻ Tue 16:33"
assert_eq "$(plain 90 "$in")" "Opus 5.5 · high · /…/worktrees/feature-x · ⎇ worktree-feature-x (wt feature-x)
ctx 42% 84k/200k │ 5h 77% left ↻ 2h10m │ week 59% left ↻ Tue 16:33"
assert_eq "$(plain 60 "$in")" "Opus 5.5 · high · feature-x · ⎇ worktree-feature-x
ctx 42% │ 5h 77% ↻ 2h10m │ wk 59% ↻ Tue 16:33"
assert_eq "$(plain 70 "$in" | sed -n 1p)" "Opus 5.5 · high · feature-x · ⎇ worktree-feature-x (wt feature-x)"
in=$(fixture worktree | jq -c 'del(.worktree.branch)')
assert_eq "$(plain "" "$in" | sed -n 1p)" "Opus 5.5 · high · /…/worktrees/feature-x · (wt feature-x)"

begin_case "keel's fixtures in the new look: API key, 200k and 1M windows"
repo="$H/example-app"
new_repo "$repo"
in=$(fixture api-key | jq -c --arg d "$repo" '.cwd = $d | .workspace.current_dir = $d')
assert_eq "$(plain "" "$in")" "Sonnet 5.5 · ~/example-app · ⎇ main
ctx █▎░░░░░░░░ 12% 24k/200k │ 5h ░░░░░░░░░░ – │ week ░░░░░░░░░░ –"
assert_eq "$(plain 60 "$in" | sed -n 2p)" "ctx 12% 24k/200k │ 5h – │ week –"
assert_eq "$(plain 30 "$in" | sed -n 2p)" "ctx 12% │ 5h – │ wk –"
in=$(fixture window-200k)
assert_eq "$(plain "" "$in")" "Sonnet 5.5 · xhigh · /work/example-app
ctx ███████▌░░ 75% 150k/200k │ 5h █▎░░░░░░░░ 12% left ↻ 2h10m │ week ████▊░░░░░ 48% left ↻ Tue 16:33"
out=$(render "" "$in")
assert_contains "$out" "${yellow}███████▌"
assert_contains "$out" "${yellow}█▎"
assert_not_contains "$out" "$red"
in=$(fixture window-1m)
assert_eq "$(plain "" "$in")" "Opus 5.5 · medium · /work/example-app
ctx ████▎░░░░░ 42% 420k/1M │ 5h █████████▌ 95% left ↻ 2h10m │ week ▎░░░░░░░░░ 2% left ↻ Tue 16:33"
assert_contains "$(render "" "$in")" "${red}▎"

begin_case "a linked git worktree shows its branch and worktree name"
repo="$H/main-repo"
new_repo "$repo"
fixture_git -C "$repo" worktree add -q -b feature-y "$H/wt-y"
mkdir -p "$H/wt-y/sub"
in=$(fixture api-key | jq -c --arg d "$H/wt-y/sub" '.cwd = $d | .workspace.current_dir = $d | .workspace.git_worktree = "wt-y"')
assert_eq "$(plain "" "$in" | sed -n 1p)" "Sonnet 5.5 · ~/wt-y/sub · ⎇ feature-y (wt wt-y)"

begin_case "a detached HEAD shows the short commit"
repo="$H/detached"
new_repo "$repo"
sha=$(fixture_git -C "$repo" rev-parse HEAD)
fixture_git -C "$repo" checkout -q --detach
in=$(fixture api-key | jq -c --arg d "$repo" '.cwd = $d | .workspace.current_dir = $d')
assert_eq "$(plain "" "$in" | sed -n 1p)" "Sonnet 5.5 · ~/detached · ⎇ ${sha:0:7}"

begin_case "a relative folder in the status data does not hang the branch lookup"
fixture api-key | jq -c '.cwd = "relative/sub" | .workspace.current_dir = "relative/sub"' > "$H/in.json"
env -i HOME="$H" PATH="$PATH" LANG=C.UTF-8 TZ=UTC0 KEEL_STATUSLINE_NOW="$now" /bin/bash "$renderer" < "$H/in.json" > "$H/out" &
pid=$!
n=0
while kill -0 "$pid" 2>/dev/null && [ "$n" -lt 50 ]; do
  sleep 0.1
  n=$((n + 1))
done
if kill -0 "$pid" 2>/dev/null; then
  kill "$pid"
  fail "the renderer still ran after 5 seconds"
fi
wait "$pid"
assert_eq "$(strip_ansi < "$H/out" | sed -n 1p)" "Sonnet 5.5 · relative/sub"

begin_case "control characters from the status data and from .git/HEAD never reach the terminal"
repo="$H/ctl"
mkdir -p "$repo/.git"
printf 'ref: refs/heads/fe\033]0;title\007at\033[2J\302\2332Kx\n' > "$repo/.git/HEAD"
in=$(jq -c -n --arg d "$repo" '{
  model: {display_name: "Op\u001b[2Jus\u0007"},
  effort: {level: "hi\u009b2Jgh"},
  cwd: $d, workspace: {current_dir: $d},
  worktree: {name: "w\u001b]0;x\u0007t", branch: "b\nc"},
  context_window: {context_window_size: 200000, used_percentage: 10}
}')
raw=$(render "" "$in")
assert_not_contains "$raw" "$(printf '\033[2J')"
assert_not_contains "$raw" "$(printf '\033]')"
assert_not_contains "$raw" "$(printf '\007')"
assert_not_contains "$raw" "$(printf '\302\233')"
assert_eq "$(printf '%s\n' "$raw" | wc -l | tr -d ' ')" "2" "line count"
assert_eq "$(printf '%s\n' "$raw" | strip_ansi | sed -n 1p)" "Op[2Jus · hi2Jgh · ~/ctl · ⎇ fe]0;titleat[2J2Kx (wt w]0;xt)"
mkdir -p "$H/ctl2"
in=$(jq -c -n --arg d "$H/ctl2/a$(printf '\033')[2Jb" '{cwd: $d}')
raw=$(render "" "$in")
assert_not_contains "$raw" "$(printf '\033[2J')"

begin_case "odd numbers and types do not break the line"
in=$(fixture normal | jq -c '.context_window.used_percentage = 104.6 | .context_window.current_usage.input_tokens = 1000.5')
assert_eq "$(plain "" "$in" | segment 1)" "ctx ██████████ 105% 376k/1M "
assert_contains "$(render "" "$in" | segment 1)" "${red}██████████"
in=$(fixture normal | jq -c '.rate_limits.five_hour.used_percentage = "50" | .rate_limits.seven_day.resets_at = "soon"')
assert_eq "$(plain "" "$in" | sed -n 2p)" "ctx ███▊░░░░░░ 38% 380k/1M │ 5h ░░░░░░░░░░ – │ week ░░░░░░░░░░ –"
in=$(fixture normal | jq -c '.rate_limits.five_hour.used_percentage = -20 | .rate_limits.seven_day.used_percentage = 140')
assert_eq "$(plain "" "$in" | sed -n 2p)" "ctx ███▊░░░░░░ 38% 380k/1M │ 5h ██████████ 100% left ↻ 2h14m │ week ░░░░░░░░░░ 0% left ↻ Thu 09:00"
in=$(fixture normal | jq -c '.context_window = "full" | .rate_limits = [1]')
assert_eq "$(plain "" "$in" | sed -n 2p)" "ctx ░░░░░░░░░░ – │ 5h ░░░░░░░░░░ – │ week ░░░░░░░░░░ –"
in=$(fixture normal | jq -c '.context_window.current_usage = null | .context_window.context_window_size = null')
assert_eq "$(plain "" "$in" | segment 1)" "ctx ███▊░░░░░░ 38% "
in=$(fixture normal | jq -c '.context_window.current_usage = null')
assert_eq "$(plain "" "$in" | segment 1)" "ctx ███▊░░░░░░ 38% 380k/1M "

begin_case "the fixture clock takes digits only; anything else is the real clock"
extra_env=(KEEL_STATUSLINE_NOW=soon)
assert_eq "$(plain "" "$(fixture normal)" | sed -n 2p)" "ctx ███▊░░░░░░ 38% 380k/1M │ 5h ░░░░░░░░░░ – │ week ░░░░░░░░░░ –"

begin_case "bad input prints one dim line and exits 0"
for bad in 'not json' '' '[1,2]' '"text"' 'null'; do
  out=$(printf '%s' "$bad" | env -i HOME="$H" PATH="$PATH" /bin/bash "$renderer")
  assert_eq "$?" "0" "exit code for '$bad'"
  assert_eq "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" "1" "line count for '$bad'"
  assert_contains "$out" "keel"
done

begin_case "without jq the renderer prints one hint and exits 0"
mkdir -p "$H/empty"
out=$(printf '%s' "$(fixture normal)" | env -i HOME="$H" PATH="$H/empty" /bin/bash "$renderer")
assert_eq "$?" "0" "exit code"
assert_contains "$out" "install jq"

begin_case "a failed write still exits 0 and writes nothing to stderr"
no_bytes() {
  if [ ! -f "$1" ] || [ -s "$1" ]; then
    fail "$2: expected an empty file, got [$(od -c "$1" 2>&1 | head -n 4)]"
  fi
}
if [ -w /dev/full ]; then
  printf '%s' "$(fixture normal)" | env -i HOME="$H" PATH="$PATH" /bin/bash "$renderer" > /dev/full 2> "$H/full-err"
  assert_eq "$?" "0" "exit code"
  no_bytes "$H/full-err" "stderr on a full disk"
fi
reader_gone() {
  python3 -c '
import os, subprocess, sys
r, w = os.pipe()
os.close(r)
with open(sys.argv[1], "rb") as i, open(sys.argv[2], "wb") as e:
    sys.exit(subprocess.call(sys.argv[3:], stdin=i, stdout=w, stderr=e))
' "$1" "$2" env -i HOME="$H" PATH="$PATH" /bin/bash "$renderer"
}
fixture normal > "$H/normal.json"
reader_gone "$H/normal.json" "$H/pipe-err"
assert_eq "$?" "0" "exit code when the reader has gone"
no_bytes "$H/pipe-err" "stderr when the reader has gone"
printf '[]' > "$H/array.json"
reader_gone "$H/array.json" "$H/hint-err"
assert_eq "$?" "0" "exit code of a hint when the reader has gone"
no_bytes "$H/hint-err" "stderr of a hint when the reader has gone"

SID2=00000000-0000-4000-8000-000000000002
wide2="5h ███████▊░░ 77% left ↻ 2h10m │ week █████▉░░░░ 59% left ↻ Tue 16:33"
plain2="5h 77% left ↻ 2h10m │ week 59% left ↻ Tue 16:33"

seed() {
  mkdir -p "$CFG/live-state"
  printf '%s\n' "$2" > "$CFG/live-state/$SID2.$1"
}

bar_cells() {
  python3 -c 'import sys; print(sys.stdin.buffer.read().decode("utf-8").split("\n")[1][4:14])'
}

auto() {
  fixture auto-400k | jq -c "$@"
}

begin_case "on Claude Code 2.1.336 or later the status line records the auto-compact window it derives"
window="$CFG/live-state/$SID2.window"
out=$(plain "" "$(fixture auto-400k)")
assert_eq "$(cat "$window" 2>&1)" "400000 claude-opus-5-5" "the recorded window"
assert_eq "$(printf '%s\n' "$out" | sed -n 2p)" "ctx ██▌░░░░░░░ 25% 100k/400k │ $wide2" "tokens against the window"
touch -t 200001010000 "$window"
touch -t 200001010001 "$H/ref"
plain "" "$(fixture auto-400k)" > /dev/null
[ "$window" -nt "$H/ref" ] && fail "an unchanged window was written again"
seed window "401000 claude-opus-5-5"
assert_eq "$(plain "" "$(fixture auto-400k)" | sed -n 2p)" "ctx ██▌░░░░░░░ 25% 100k/401k │ $wide2" "a recording that fits the percent is kept"
assert_eq "$(cat "$window")" "401000 claude-opus-5-5" "kept as it was"
for stale in "300000 claude-opus-5-5" "400000 claude-sonnet-5-5" "junk" "400000" "99999999 claude-opus-5-5"; do
  seed window "$stale"
  plain "" "$(fixture auto-400k)" > /dev/null
  assert_eq "$(cat "$window")" "400000 claude-opus-5-5" "a recording of '$stale' is replaced"
done
in=$(auto '.context_window.total_input_tokens = 147125 | .context_window.used_percentage = 98
  | .context_window.current_usage = {input_tokens: 147125, cache_creation_input_tokens: 0, cache_read_input_tokens: 0}')
plain "" "$in" > /dev/null
assert_eq "$(cat "$window")" "150000 claude-opus-5-5" "the roundest size the whole percent allows"
in=$(auto '.context_window.total_input_tokens = 29425 | .context_window.used_percentage = 20
  | .context_window.current_usage = {input_tokens: 29425, cache_creation_input_tokens: 0, cache_read_input_tokens: 0}')
plain "" "$in" > /dev/null
assert_eq "$(cat "$window")" "150000 claude-opus-5-5" "a whole percent of 20 still finds 150k"
in=$(auto '.context_window.total_input_tokens = 75000 | .context_window.used_percentage = 25
  | .context_window.current_usage = {input_tokens: 100000, cache_creation_input_tokens: 0, cache_read_input_tokens: 0}')
assert_eq "$(plain "" "$in" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" "ctx ██▌░░░░░░░ 25% 75k/300k" "the percent's own token count"
assert_eq "$(cat "$window")" "300000 claude-opus-5-5" "derived from total_input_tokens"
in=$(auto '.context_window.total_input_tokens = 19600 | .context_window.used_percentage = 10 | .context_window.context_window_size = 196000
  | .context_window.current_usage = {input_tokens: 19600, cache_creation_input_tokens: 0, cache_read_input_tokens: 0}')
plain "" "$in" > /dev/null
assert_eq "$(cat "$window")" "190000 claude-opus-5-5" "the roundest size that fits the context"
rm -f "$window" "$H/ref"
mkdir -p "$window"
assert_eq "$(plain "" "$(fixture auto-400k)" | sed -n 2p)" "ctx ██▌░░░░░░░ 25% 100k/400k │ $wide2" "a folder in place of the recording"
assert_eq "$(ls -A "$window")" "" "nothing written into the folder"
rmdir "$window"
for left in "$CFG"/live-state/*.tmp; do
  [ -e "$left" ] && fail "a temporary file was left: $left"
done

begin_case "the window is not derived below 10% or before Claude Code 2.1.336, and not recorded remotely"
window="$CFG/live-state/$SID2.window"
low=$(auto '.context_window.total_input_tokens = 20000 | .context_window.used_percentage = 5
  | .context_window.current_usage = {input_tokens: 20000, cache_creation_input_tokens: 0, cache_read_input_tokens: 0}')
assert_eq "$(plain "" "$low" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" "ctx ▌░░░░░░░░░ 5% 20k" "no size below 10%"
[ -e "$window" ] && fail "a window was recorded below 10%"
seed window "400000 claude-opus-5-5"
assert_eq "$(plain "" "$low" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" "ctx ▌░░░░░░░░░ 5% 20k/400k" "a recording gives the size below 10%"
seed window "400000 claude-sonnet-5-5"
assert_eq "$(plain "" "$low" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" "ctx ▌░░░░░░░░░ 5% 20k" "not another model's recording"
rm -f "$window"
for version in 2.1.335 2.0.999 1.9 junk ""; do
  assert_eq "$(plain "" "$(auto --arg v "$version" '.version = $v')" | sed -n 2p)" "ctx ██▌░░░░░░░ 25% 100k/1M │ $wide2" "version '$version'"
  [ -e "$window" ] && fail "a window was recorded on version '$version'"
done
assert_eq "$(plain "" "$(auto 'del(.version)')" | sed -n 2p)" "ctx ██▌░░░░░░░ 25% 100k/1M │ $wide2" "no version"
extra_env=(CLAUDE_CODE_REMOTE=true)
assert_eq "$(plain "" "$(fixture auto-400k)" | sed -n 2p)" "ctx ██▌░░░░░░░ 25% 100k/400k │ $wide2" "remote"
[ -e "$window" ] && fail "a window was recorded in a remote session"
extra_env=()
assert_eq "$(plain "" "$(auto '.context_window.total_input_tokens = 990000 | .context_window.used_percentage = 99
  | .context_window.current_usage = {input_tokens: 990000, cache_creation_input_tokens: 0, cache_read_input_tokens: 0}')" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" \
  "ctx █████████▉ 99% 990k/1M" "auto-compact off: the window is the full context"
assert_eq "$(cat "$window")" "1000000 claude-opus-5-5" "auto-compact off"

begin_case "an unsafe session id or an unwritable folder records nothing and still draws"
for sid in "../x" "a/b" ".hidden" "" "x y"; do
  out=$(plain "" "$(auto --arg s "$sid" '.session_id = $s')")
  assert_eq "$(printf '%s\n' "$out" | sed -n 2p)" "ctx ██▌░░░░░░░ 25% 100k/400k │ $wide2" "session id '$sid'"
done
found=$(find "$H" -name '*.window' 2>/dev/null)
assert_eq "$found" "" "files written for unsafe session ids"
rm -rf "$CFG/live-state"
printf 'x' > "$CFG/live-state"
printf '%s' "$(fixture auto-400k)" | env -i HOME="$H" PATH="$PATH" LANG=C.UTF-8 TZ=UTC0 KEEL_STATUSLINE_NOW="$now" \
  /bin/bash "$renderer" > "$H/out" 2> "$H/err"
assert_eq "$?" "0" "exit code"
assert_eq "$(strip_ansi < "$H/out" | sed -n 2p)" "ctx ██▌░░░░░░░ 25% 100k/400k │ $wide2" "drawn"
assert_eq "$(cat "$H/err")" "" "stderr"
rm -f "$CFG/live-state"
mkdir -p "$H/cfg"
extra_env=(CLAUDE_CONFIG_DIR="$H/cfg/")
plain "" "$(fixture auto-400k)" > /dev/null
assert_eq "$(cat "$H/cfg/live-state/$SID2.window" 2>&1)" "400000 claude-opus-5-5" "in CLAUDE_CONFIG_DIR"
extra_env=()

begin_case "the nudge point: a tick in the bar, 'nudge' in the plain tier, nothing in the compact tier"
seed window "400000 claude-opus-5-5"
seed nudge-at 300000
in=$(fixture auto-400k)
assert_eq "$(plain "" "$in" | sed -n 2p)" "ctx ██▌░░░░│░░ 25% 100k/400k │ $wide2" "bars"
assert_eq "$(plain "" "$in" | bar_cells)" "██▌░░░░│░░" "the tick is inside the bar"
assert_eq "$(plain 90 "$in" | sed -n 2p)" "ctx 25% 100k/400k nudge 300k │ $plain2" "plain"
assert_eq "$(plain 60 "$in" | sed -n 2p)" "ctx 25% │ 5h 77% ↻ 2h10m │ wk 59% ↻ Tue 16:33" "compact"
with=$(plain "" "$in" | sed -n 2p)
rm -f "$CFG/live-state/$SID2.nudge-at"
without=$(plain "" "$in" | sed -n 2p)
assert_eq "${#with}" "${#without}" "the tick keeps the bar's width"
assert_eq "$(plain 90 "$in" | sed -n 2p)" "ctx 25% 100k/400k │ $plain2" "no point recorded: no label"
seed nudge-at 300000
raw=$(render "" "$in" | sed -n 2p)
assert_contains "$raw" "░░░░${reset}│"
assert_not_contains "$raw" "$yellow"
assert_not_contains "$raw" "$red"

begin_case "the tick sits in the cell that holds the point, and the fill covers it"
seed window "400000 claude-opus-5-5"
for pair in "300000=██▌░░░░│░░" "399999=██▌░░░░░░│" "500000=██▌░░░░░░│" "160000=██▌░│░░░░░" "100000=██▌░░░░░░░" "40000=██▌░░░░░░░" "1=██▌░░░░░░░"; do
  seed nudge-at "${pair%%=*}"
  assert_eq "$(plain "" "$(fixture auto-400k)" | bar_cells)" "${pair#*=}" "point ${pair%%=*}"
done
seed nudge-at 300000
in=$(auto '.context_window.used_percentage = 75 | .context_window.total_input_tokens = 300000
  | .context_window.current_usage = {input_tokens: 300000, cache_creation_input_tokens: 0, cache_read_input_tokens: 0}')
assert_eq "$(plain "" "$in" | bar_cells)" "███████▌░░" "covered once the fill reaches its cell"
assert_eq "$(plain 90 "$in" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" "ctx 75% 300k/400k nudge 300k" "the label stays"

begin_case "the tick on a Claude Code before 2.1.336 uses the full window"
seed nudge-at 150000
in=$(fixture worktree | jq -c --arg s "$SID2" '.session_id = $s')
assert_eq "$(plain "" "$in" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" "ctx ████▎░░│░░ 42% 84k/200k" "bars"
assert_eq "$(plain 90 "$in" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" "ctx 42% 84k/200k nudge 150k" "plain"

begin_case "no tick or label while compaction is off, without a size, or for a bad point"
seed window "400000 claude-opus-5-5"
seed nudge-at 300000
in=$(fixture auto-400k)
for value in false '"false"'; do
  printf '{"pluginConfigs": {"keel@keel": {"options": {"compaction": %s}}}}\n' "$value" > "$CFG/settings.json"
  assert_eq "$(plain "" "$in" | bar_cells)" "██▌░░░░░░░" "compaction $value"
  assert_eq "$(plain 90 "$in" | sed -n 2p)" "ctx 25% 100k/400k │ $plain2" "compaction $value, plain"
done
for value in true '"true"' '"off"' null; do
  printf '{"pluginConfigs": {"keel@keel": {"options": {"compaction": %s}}}}\n' "$value" > "$CFG/settings.json"
  assert_eq "$(plain "" "$in" | bar_cells)" "██▌░░░░│░░" "compaction $value"
done
printf '{broken' > "$CFG/settings.json"
assert_eq "$(plain "" "$in" | bar_cells)" "██▌░░░░│░░" "broken settings"
rm -f "$CFG/settings.json"
for bad in abc 0 -5 "" "300000 x" 99999999999; do
  seed nudge-at "$bad"
  assert_eq "$(plain "" "$in" | bar_cells)" "██▌░░░░░░░" "point '$bad'"
  assert_eq "$(plain 90 "$in" | sed -n 2p)" "ctx 25% 100k/400k │ $plain2" "point '$bad', plain"
done
seed nudge-at 300000
rm -f "$CFG/live-state/$SID2.window"
low=$(auto '.context_window.total_input_tokens = 20000 | .context_window.used_percentage = 5
  | .context_window.current_usage = {input_tokens: 20000, cache_creation_input_tokens: 0, cache_read_input_tokens: 0}')
assert_eq "$(plain "" "$low" | bar_cells)" "▌░░░░░░░░░" "no size: no tick"
assert_eq "$(plain 90 "$low" | sed -n 2p | awk -F ' │ ' '{ print $1 }')" "ctx 5% 20k nudge 300k" "no size: the label stays"

finish

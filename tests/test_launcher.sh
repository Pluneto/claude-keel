#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

launcher="$plugin/scripts/claude-tmux"
pty_run="$root/tests/pty_run.py"
tmux_home=$(mktemp -d /tmp/keel-tmux.XXXXXX)
tmux_home=$(cd "$tmux_home" && pwd -P)
trap 'kill_private_servers; rm -rf "$scratch" "$tmux_home"' EXIT

kill_private_servers() {
  local s
  for s in "$tmux_home"/tmux-*/*; do
    [ -S "$s" ] && tmux -S "$s" kill-server 2>/dev/null
  done
  return 0
}

need_tool tmux || finish
need_tool zsh

tools="$scratch/tools"
mkdir -p "$tools"
for t in tr cmp mktemp rm stty; do
  ln -s "$(command -v "$t")" "$tools/$t"
done
with_tmux="$scratch/with-tmux"
mkdir -p "$with_tmux"
if command -v tmux >/dev/null 2>&1; then
  ln -s "$(command -v tmux)" "$with_tmux/tmux"
fi

fake="$scratch/fake-claude"
mkdir -p "$fake"
cat > "$fake/claude" <<'EOF'
#!/bin/sh
{
  printf 'args:'
  for a in "$@"; do printf ' [%s]' "$a"; done
  printf '\n'
  printf 'tmux:%s\n' "${TMUX:+yes}"
  printf 'socket:%s\n' "${TMUX%%,*}"
  printf 'autotype:%s\n' "${KEEL_AUTOTYPE:-}"
  printf 'caller:%s\n' "${KEEL_TEST_CALLER:-}"
  printf 'new:%s\n' "${KEEL_TEST_NEW:-}"
  printf 'pwd:%s\n' "$PWD"
  printf 'term:%s\n' "${TERM:-}"
  printf 'pid:%s\n' "$$"
  if [ -n "${TMUX:-}" ]; then
    printf 'session:%s\n' "$(tmux display-message -p '#{session_name}')"
    printf 'server:%s\n' "$(tmux display-message -p '#{pid}')"
  fi
} >> "$KEEL_TEST_RECORD"
case " $* " in
  *" --keel-test-hold "*) while [ ! -e "$KEEL_TEST_RELEASE" ]; do /bin/sleep 0.1; done ;;
  *" --keel-test-status-7 "*) exit 7 ;;
esac
[ "${1:-}" = "--version" ] && echo "2.1.300 (Claude Code)"
exit 0
EOF
chmod +x "$fake/claude"

caller_value="kept a'b \$x"

record() {
  cat "$scratch/record" 2>/dev/null
}

on_terminal() {
  local path=$1
  shift
  rm -f "$scratch/record" "$scratch/pty.out"
  python3 "$pty_run" 30 "$scratch/pty.out" env -i HOME="$H" PATH="$path" TMUX_TMPDIR="$tmux_home" TMPDIR="$tmux_home" \
    TERM=xterm-256color LANG=C KEEL_TEST_RECORD="$scratch/record" KEEL_TEST_CALLER="$caller_value" "$@"
}

screen_text() {
  cat "$scratch/pty.out" 2>/dev/null
}

wait_until() {
  local n=0
  until "${@:2}"; do
    [ "$n" -ge "$1" ] && return 1
    sleep 0.1
    n=$((n + 1))
  done
}

running() {
  [ -n "$1" ] && kill -0 "$1" 2>/dev/null
}

ended() {
  ! running "$1"
}

field() {
  sed -n "s/^$1://p" "$2" 2>/dev/null | head -n 1
}

held_pid=""

started() {
  grep -q '^server:[0-9]' "$1" 2>/dev/null
}

drawn() {
  grep -a -q -F '[claude-' "$1" 2>/dev/null
}

start_held() {
  local name=$1
  shift
  rm -f "$scratch/rec-$name" "$scratch/hup-$name" "$scratch/keys-$name" "$scratch/release-$name" "$scratch/pty-$name.out"
  (cd "$H" && python3 "$pty_run" 30 "$scratch/pty-$name.out" --hangup-when "$scratch/hup-$name" --type-when "$scratch/keys-$name" \
    env -i HOME="$H" PATH="$fake:$with_tmux:$tools" TMUX_TMPDIR="$tmux_home" TMPDIR="$tmux_home" TERM=xterm-256color LANG=C \
    KEEL_TEST_RECORD="$scratch/rec-$name" KEEL_TEST_RELEASE="$scratch/release-$name" "$launcher" "$@" --keel-test-hold) &
  held_pid=$!
  wait_until 150 started "$scratch/rec-$name" || fail "the session $name did not start: $(cat "$scratch/pty-$name.out" 2>/dev/null)"
  wait_until 150 drawn "$scratch/pty-$name.out" || fail "tmux drew no status line for the session $name: $(cat "$scratch/pty-$name.out" 2>/dev/null)"
}

assert_no_status_file() {
  local f
  for f in "$tmux_home"/keel-status.*; do
    if [ -e "$f" ]; then
      fail "$1: the status file $f was left behind"
      rm -f "$f"
    fi
  done
}

tty_settings() {
  local saved lflag rest
  saved=$(cat "$1" 2>/dev/null) || return 1
  [ -n "$saved" ] || return 1
  case $saved in
    gfmt1:*:lflag=*) ;;
    *) printf '%s\n' "$saved"; return 0 ;;
  esac
  lflag=${saved#*:lflag=}
  rest=${lflag#*:}
  lflag=${lflag%%:*}
  case $lflag in
    ''|*[!0-9a-fA-F]*) printf '%s\n' "$saved"; return 0 ;;
  esac
  printf '%s:lflag=%x:%s\n' "${saved%%:lflag=*}" "$((0x$lflag & ~0x20000000))" "$rest"
}

server_answers() {
  TMUX_TMPDIR="$tmux_home" tmux -L "$1" list-sessions >/dev/null 2>&1
}

socket_of() {
  local path
  path=$(field socket "$scratch/rec-$1")
  printf '%s' "${path##*/}"
}

assert_all_ended() {
  local name=$1 how=$2 pid server socket
  pid=$(field pid "$scratch/rec-$name")
  server=$(field server "$scratch/rec-$name")
  socket=$(socket_of "$name")
  if [ -z "$pid" ] || [ -z "$server" ] || [ -z "$socket" ]; then
    fail "$how: the stand-in recorded no pid, server or socket"
  fi
  wait_until 100 ended "$pid" || fail "$how: claude (pid $pid) still runs"
  wait_until 100 ended "$server" || fail "$how: keel's tmux server (pid $server) still runs"
  ! server_answers "$socket" || fail "$how: a tmux server still answers on $socket"
}

ends_on() {
  local how=$1 name=$2 screen
  start_held "$name"
  case $how in
    hang-up) : > "$scratch/hup-$name" ;;
    detach-client) TMUX_TMPDIR="$tmux_home" tmux -L "$(socket_of "$name")" detach-client ;;
    detach-key) printf '\002d' > "$scratch/keys-$name.tmp" && mv "$scratch/keys-$name.tmp" "$scratch/keys-$name" ;;
    kill-client) kill "$(TMUX_TMPDIR="$tmux_home" tmux -L "$(socket_of "$name")" list-clients -F '#{client_pid}' | head -n 1)" ;;
  esac
  assert_all_ended "$name" "$how"
  wait "$held_pid"
  assert_no_status_file "$how"
  screen=$(cat "$scratch/pty-$name.out" 2>/dev/null)
  if [ "$how" != hang-up ]; then
    assert_not_contains "$screen" "Reattach"
    assert_not_contains "$screen" "tmux -L"
  fi
  if [ "$how" = detach-key ]; then
    assert_contains "$screen" "[detached"
    assert_contains "$screen" "claude --continue"
  fi
  : > "$scratch/release-$name"
  kill_private_servers
}

begin_case "on a terminal, subcommands and the print, version and help flags run plain claude outside tmux"
for args in "--version" "-v" "mcp list" "plugin install x" "update" "doctor" "setup-token" "auto-mode" "-h" \
  "--help" "-p hi" "--print hi" "-cp hi" "--model opus -p hi" "--bg task" "--background task" "--desktop" \
  "--tmux" "--tmux=classic" "--cloud" "--print=json" "--remote task" "--remote=task" "--init-only" \
  "--dangerously-skip-permissions daemon status" "--allow-dangerously-skip-permissions daemon logs" \
  "--model x mcp list" "--verbose doctor" "--model opus plugins list" "--debug api kill abc" \
  "--settings s.json update" "--model x agents" "--model x ultrareview 12" "--model x remote-control" \
  "--verbose rc" "--debug api self-hosted-runner" "--verbose import-conversations a.json" \
  "--verbose apply-project-settings" "--verbose remote" "--verbose sync" "--verbose bridge" \
  "--verbose self-hosted-agent-proxy start" "--verbose design-login" "--verbose workspace-trust" \
  "--verbose worktree-hook" "--verbose sandbox" "--verbose edit-chrome-settings" "--verbose edit-hook" \
  "--verbose edit-memory-settings" "--verbose edit-permission-rules" "--verbose edit-sandbox-settings" \
  "--verbose edit-skill-overrides" "--verbose project help" \
  "--dangerously-skip-permissions --allow-dangerously-skip-permissions daemon status"; do
  read -r -a words <<< "$args"
  on_terminal "$fake:$with_tmux:$tools" "$launcher" "${words[@]}" || fail "'$args' failed: $(screen_text)"
  rec=$(record)
  assert_contains "$rec" "args: [${args// /] [}]"
  assert_contains "$rec" "tmux:
"
  assert_contains "$rec" "autotype:1"
  assert_contains "$rec" "caller:$caller_value"
done
on_terminal "$fake:$with_tmux:$tools" "$launcher" --version
assert_contains "$(screen_text)" "2.1.300 (Claude Code)"
[ -z "$(ls -A "$tmux_home")" ] || fail "a tmux server was started for a plain run"

begin_case "arguments reach claude unchanged"
out=$(env -i HOME="$H" PATH="$fake:$with_tmux:$tools" KEEL_TEST_RECORD="$scratch/record" \
  "$launcher" -p "two words" "it's" '$HOME' "" "-- x" < /dev/null 2>&1) || fail "failed: $out"
assert_contains "$(record)" "args: [-p] [two words] [it's] [\$HOME] [] [-- x]"

begin_case "a run that is not on a terminal stays out of tmux"
rm -f "$scratch/record"
out=$(env -i HOME="$H" PATH="$fake:$with_tmux:$tools" KEEL_TEST_RECORD="$scratch/record" \
  "$launcher" "fix the bug" < /dev/null 2>&1) || fail "failed: $out"
assert_contains "$(record)" "tmux:
"

begin_case "inside tmux claude runs in the current pane"
on_terminal "$fake:$with_tmux:$tools" TMUX="/tmp/elsewhere,1,0" TMUX_PANE="%3" "$launcher" "fix the bug" \
  || fail "failed: $(screen_text)"
assert_contains "$(record)" "args: [fix the bug]"
assert_contains "$(record)" "autotype:1"
[ -z "$(ls -A "$tmux_home")" ] || fail "a tmux server was started from inside tmux"

begin_case "without tmux claude runs plain and the user is told how to get it"
on_terminal "$fake:$tools" "$launcher" "fix it" || fail "failed: $(screen_text)"
assert_contains "$(record)" "tmux:
"
assert_contains "$(record)" "autotype:1"
assert_contains "$(screen_text)" "tmux is not installed"
assert_contains "$(screen_text)" "install tmux"

begin_case "a missing claude is reported, and claude-tmux never runs itself"
out=$(env -i HOME="$H" PATH="$tools" "$launcher" --version 2>&1) && fail "succeeded without claude"
assert_contains "$out" "claude is not on your PATH"
loop="$scratch/loop"
mkdir -p "$loop"
ln -s "$launcher" "$loop/claude"
out=$(env -i HOME="$H" PATH="$loop:$tools" "$launcher" --version 2>&1) && fail "ran with claude-tmux as claude"
assert_contains "$out" "is claude-tmux itself"
rm "$loop/claude"
cp "$launcher" "$loop/claude"
out=$(env -i HOME="$H" PATH="$loop:$tools" "$launcher" --version 2>&1) && fail "ran with a copy of claude-tmux as claude"
assert_contains "$out" "is claude-tmux itself"

begin_case "an interactive run goes into its own tmux server with the caller's environment"
proj="$H/My Proj.v2 $(printf '\303\274')"
mkdir -p "$proj"
(cd "$proj" && on_terminal "$fake:$with_tmux:$tools" "$launcher" "fix the bug" --model opus "it's") \
  || fail "failed: $(screen_text)"
rec=$(record)
assert_contains "$rec" "args: [fix the bug] [--model] [opus] [it's]"
assert_contains "$rec" "tmux:yes"
assert_contains "$rec" "autotype:1"
assert_contains "$rec" "caller:$caller_value"
assert_contains "$rec" "pwd:$proj"
assert_contains "$rec" "socket:$tmux_home/"
assert_contains "$rec" "/keel-My-Proj-v2--"
assert_contains "$rec" "session:claude-My-Proj-v2--"
assert_not_contains "$rec" "term:xterm-256color"
for s in "$tmux_home"/tmux-*/*; do
  if [ -S "$s" ] && tmux -S "$s" has-session 2>/dev/null; then
    fail "the tmux server $s still runs after claude exited"
  fi
done
for args in "--dangerously-skip-permissions fix it" "--model opus daemon status"; do
  read -r -a words <<< "$args"
  (cd "$proj" && on_terminal "$fake:$with_tmux:$tools" "$launcher" "${words[@]}") || fail "'$args' failed: $(screen_text)"
  assert_contains "$(record)" "args: [${args// /] [}]"
  assert_contains "$(record)" "tmux:yes"
done

begin_case "an option value that equals a subcommand name runs plain; the --option=value form and other values go into tmux"
proj="$H/values"
mkdir -p "$proj"
for args in "-w auth:" "--worktree=auth:yes" "-w feature-x:yes"; do
  want=${args##*:}
  args=${args%:*}
  read -r -a words <<< "$args"
  (cd "$proj" && on_terminal "$fake:$with_tmux:$tools" "$launcher" "${words[@]}") || fail "'$args' failed: $(screen_text)"
  assert_contains "$(record)" "args: [${args// /] [}]"
  assert_contains "$(record)" "tmux:$want
"
done

begin_case "a second session started while the first still runs gets the second shell's environment"
proj="$H/same-folder"
mkdir -p "$proj"
release="$scratch/release"
rm -f "$release" "$scratch/record1" "$scratch/record2"
(cd "$proj" && python3 "$pty_run" 30 "$scratch/pty1.out" env -i HOME="$H" PATH="$fake:$with_tmux:$tools" \
  TMUX_TMPDIR="$tmux_home" TERM=xterm-256color LANG=C KEEL_TEST_RECORD="$scratch/record1" \
  KEEL_TEST_RELEASE="$release" KEEL_TEST_CALLER=first KEEL_AUTOTYPE=0 "$launcher" --keel-test-hold) &
first=$!
n=0
until grep -q '^session:' "$scratch/record1" 2>/dev/null || [ "$n" -ge 150 ]; do
  sleep 0.1
  n=$((n + 1))
done
rec1=$(cat "$scratch/record1" 2>/dev/null)
assert_contains "$rec1" "caller:first"
assert_contains "$rec1" "new:
"
(cd "$proj" && python3 "$pty_run" 30 "$scratch/pty2.out" env -i HOME="$H" PATH="$fake:$with_tmux:$tools" \
  TMUX_TMPDIR="$tmux_home" TERM=xterm-256color LANG=C KEEL_TEST_RECORD="$scratch/record2" \
  KEEL_TEST_CALLER=second KEEL_TEST_NEW=only-second KEEL_AUTOTYPE=0 "$launcher" "fix it") \
  || fail "the second session failed: $(cat "$scratch/pty2.out" 2>/dev/null)"
kill -0 "$first" 2>/dev/null || fail "the first session ended before the second one ran, so this proves nothing"
rec2=$(cat "$scratch/record2" 2>/dev/null)
assert_contains "$rec2" "args: [fix it]"
assert_contains "$rec2" "tmux:yes"
assert_contains "$rec2" "caller:second"
assert_contains "$rec2" "new:only-second"
assert_contains "$rec2" "autotype:1"
socket1=$(printf '%s\n' "$rec1" | sed -n 's/^socket://p')
socket2=$(printf '%s\n' "$rec2" | sed -n 's/^socket://p')
if [ -z "$socket1" ] || [ "$socket1" = "$socket2" ]; then
  fail "both sessions used the tmux server '$socket1'"
fi
: > "$release"
wait "$first" || fail "the first session failed: $(cat "$scratch/pty1.out" 2>/dev/null)"

begin_case "arguments and a folder ending in a semicolon reach claude in tmux unchanged"
proj="$H/odd;"
mkdir -p "$proj"
(cd "$proj" && on_terminal "$fake:$with_tmux:$tools" "$launcher" 'review this;' 'a\;' ';' 'x;;' 'last') \
  || fail "failed: $(screen_text)"
rec=$(record)
assert_contains "$rec" "args: [review this;] [a\\;] [;] [x;;] [last]"
assert_contains "$rec" "tmux:yes"
assert_contains "$rec" "pwd:$proj"
proj="$H/fmt #{session_name}"
mkdir -p "$proj"
(cd "$proj" && on_terminal "$fake:$with_tmux:$tools" "$launcher" "fix it") || fail "failed: $(screen_text)"
assert_contains "$(record)" "tmux:yes"
assert_contains "$(record)" "pwd:$proj
"

begin_case "a claude found through a relative or an empty PATH entry runs"
(cd "$fake" && on_terminal ":$with_tmux:$tools" "$launcher" --version) || fail "failed: $(screen_text)"
assert_contains "$(record)" "args: [--version]"
mkdir -p "$H/rel"
ln -s "$fake/claude" "$H/rel/claude"
(cd "$H" && on_terminal "rel:$with_tmux:$tools" "$launcher" --version) || fail "failed: $(screen_text)"
assert_contains "$(record)" "args: [--version]"
(cd "$H" && on_terminal "rel:$with_tmux:$tools" "$launcher" "fix it") || fail "failed: $(screen_text)"
assert_contains "$(record)" "args: [fix it]"
assert_contains "$(record)" "tmux:yes"
mkdir -p "$H/a=b"
ln -s "$fake/claude" "$H/a=b/claude"
(cd "$H" && on_terminal "$H/a=b:$with_tmux:$tools" "$launcher" "fix it") || fail "failed: $(screen_text)"
assert_contains "$(record)" "args: [fix it]"
assert_contains "$(record)" "tmux:yes"

begin_case "closing the terminal ends claude and keel's tmux server"
ends_on hang-up closed

begin_case "killing the tmux client ends claude and keel's tmux server"
ends_on kill-client client-killed

begin_case "a deliberate detach ends claude and keel's tmux server; the detach key also says how to continue"
ends_on detach-client detached
ends_on detach-key key-detached

begin_case "keel's settings win over destroy-unattached off and exit-empty off in the user's ~/.tmux.conf"
printf 'set -g destroy-unattached off\nset -g exit-empty off\n' > "$H/.tmux.conf"
ends_on hang-up conf-closed
ends_on detach-client conf-detached
ends_on detach-key conf-key-detached

begin_case "a normal exit of claude returns its status, adds no line and leaves nothing running"
printf 'set -g exit-empty off\n' > "$H/.tmux.conf"
for want in 0 7; do
  args=("fix it")
  [ "$want" = 7 ] && args=("fix it" --keel-test-status-7)
  (cd "$H" && on_terminal "$fake:$with_tmux:$tools" "$launcher" "${args[@]}")
  assert_eq "$?" "$want" "the launcher's exit status"
  assert_contains "$(screen_text)" "[exited]"
  assert_not_contains "$(screen_text)" "claude-tmux:"
  server=$(field server "$scratch/record")
  wait_until 100 ended "$server" || fail "keel's tmux server (pid $server) still runs"
  assert_no_status_file "a normal exit with status $want"
done

begin_case "a TMPDIR that cannot hold the status file still gives claude's status"
(cd "$H" && on_terminal "$fake:$with_tmux:$tools" TMPDIR="$H/missing" "$launcher" "fix it" --keel-test-status-7)
assert_eq "$?" 7 "the launcher's exit status"
assert_not_contains "$(screen_text)" "claude-tmux:"

begin_case "when keel's tmux server dies under its client, the terminal settings come back"
rm -f "$scratch/rec-killed" "$scratch/stty-before" "$scratch/stty-after"
(cd "$H" && python3 "$pty_run" 30 "$scratch/pty-killed.out" env -i HOME="$H" PATH="$fake:$with_tmux:$tools" \
  TMUX_TMPDIR="$tmux_home" TMPDIR="$tmux_home" TERM=xterm-256color LANG=C KEEL_TEST_RECORD="$scratch/rec-killed" \
  KEEL_TEST_RELEASE="$scratch/release-killed" /bin/sh -c 'stty -g > "$1"; "$0" --keel-test-hold; stty -g > "$2"' \
  "$launcher" "$scratch/stty-before" "$scratch/stty-after") &
killed_pty=$!
wait_until 150 started "$scratch/rec-killed" || fail "the session did not start"
wait_until 150 drawn "$scratch/pty-killed.out" || fail "tmux drew no status line"
kill -9 "$(field server "$scratch/rec-killed")"
wait "$killed_pty"
assert_contains "$(cat "$scratch/pty-killed.out" 2>/dev/null)" "server exited unexpectedly"
tty_before=$(tty_settings "$scratch/stty-before") || tty_before="(none)"
tty_after=$(tty_settings "$scratch/stty-after") || tty_after="(none)"
if [ "$tty_before" = "(none)" ] || [ "$tty_before" != "$tty_after" ]; then
  fail "the terminal settings changed: before $(cat "$scratch/stty-before" 2>/dev/null), after $(cat "$scratch/stty-after" 2>/dev/null)"
fi
wait_until 100 ended "$(field pid "$scratch/rec-killed")" || fail "claude still runs after its tmux server died"
assert_no_status_file "a killed server"
kill_private_servers

begin_case "a tmux server left on the socket name of an earlier run keeps its session"
(cd "$H" && on_terminal "$fake:$with_tmux:$tools" /bin/sh -c \
  'printf %s "$$" > "$1"; tmux -L "keel-home-$$" new-session -d -s earlier /bin/sleep 60 && exec "$0" "fix it"' \
  "$launcher" "$scratch/earlier-pid") || fail "failed: $(screen_text)"
assert_contains "$(record)" "tmux:yes"
earlier="keel-home-$(cat "$scratch/earlier-pid" 2>/dev/null)"
used=$(field socket "$scratch/record")
[ "${used##*/}" != "$earlier" ] || fail "claude ran in the earlier server $earlier"
TMUX_TMPDIR="$tmux_home" tmux -L "$earlier" has-session -t =earlier 2>/dev/null \
  || fail "the earlier server's session on $earlier was ended"
kill_private_servers

begin_case "closing one terminal leaves a second claude-tmux session running"
start_held first
first_pty=$held_pid
start_held second
second_pty=$held_pid
first_socket=$(socket_of first)
second_socket=$(socket_of second)
[ "$first_socket" != "$second_socket" ] || fail "both sessions use the tmux server $first_socket"
: > "$scratch/hup-first"
assert_all_ended first "the first terminal closed"
wait "$first_pty"
running "$(field pid "$scratch/rec-second")" || fail "the second claude ended with the first terminal"
running "$(field server "$scratch/rec-second")" || fail "the second tmux server ended with the first terminal"
TMUX_TMPDIR="$tmux_home" tmux -L "$second_socket" has-session 2>/dev/null || fail "the second session is gone"
: > "$scratch/release-second"
wait "$second_pty" || fail "the second session failed: $(cat "$scratch/pty-second.out" 2>/dev/null)"
assert_contains "$(cat "$scratch/pty-second.out" 2>/dev/null)" "[exited]"
kill_private_servers

begin_case "a session that a tmux hook keeps alive after a detach is named for a reattach, and its server ends with claude"
printf "set-hook -g session-created 'set-option destroy-unattached off'\n" > "$H/.tmux.conf"
start_held kept
TMUX_TMPDIR="$tmux_home" tmux -L "$(socket_of kept)" detach-client
wait "$held_pid"
screen=$(cat "$scratch/pty-kept.out" 2>/dev/null)
assert_contains "$screen" "tmux -L keel-"
assert_contains "$screen" " attach"
assert_not_contains "$screen" "claude --continue"
running "$(field pid "$scratch/rec-kept")" || fail "claude ended although a hook keeps its session"
python3 "$pty_run" 30 "$scratch/pty-reattach.out" env -i HOME="$H" PATH="$with_tmux:$tools" TMUX_TMPDIR="$tmux_home" \
  TERM=xterm-256color LANG=C tmux -L "$(socket_of kept)" attach &
reattach=$!
wait_until 150 drawn "$scratch/pty-reattach.out" || fail "the reattach drew no status line"
: > "$scratch/release-kept"
wait "$reattach"
assert_contains "$(cat "$scratch/pty-reattach.out" 2>/dev/null)" "[exited]"
server=$(field server "$scratch/rec-kept")
wait_until 100 ended "$server" || fail "keel's tmux server (pid $server) still runs after claude exited in the reattached session"
assert_no_status_file "an exit after a reattach"
kill_private_servers

begin_case "claude-tmux --version and mcp list run outside tmux from bash and zsh on a terminal"
for sh in bash zsh; do
  command -v "$sh" >/dev/null 2>&1 || continue
  shell_path=$(command -v "$sh")
  for args in "--version" "mcp list"; do
    on_terminal "$fake:$with_tmux:$tools" "$shell_path" -c "\"\$0\" $args" "$launcher" \
      || fail "$sh: $args failed: $(screen_text)"
    assert_contains "$(record)" "args: [${args// /] [}]"
    assert_contains "$(record)" "tmux:
"
  done
done

alias_runs() {
  local sh shell_path args interactive
  for sh in bash zsh; do
    command -v "$sh" >/dev/null 2>&1 || continue
    shell_path=$(command -v "$sh")
    interactive=-ic
    [ "$sh" = zsh ] && interactive=-dic
    for args in "--version" "mcp list"; do
      on_terminal "$fake:$with_tmux:$tools" "$shell_path" "$interactive" "claude $args" \
        || fail "$sh: claude $args failed: $(screen_text)"
      assert_contains "$(record)" "args: [${args// /] [}]"
      assert_contains "$(record)" "tmux:
"
      assert_contains "$(record)" "autotype:1"
    done
    (cd "$H" && on_terminal "$fake:$with_tmux:$tools" "$shell_path" "$interactive" "claude 'fix it'") \
      || fail "$sh: interactive claude failed: $(screen_text)"
    assert_contains "$(record)" "args: [fix it]"
    assert_contains "$(record)" "tmux:yes"
  done
}

begin_case "through keel's alias line in bash and zsh, claude --version and mcp list stay out of tmux and a session goes in"
out=$(keel setup --alias=bash,zsh 2>&1) || fail "setup failed: $out"
alias_runs

begin_case "keel's alias line works for a config folder whose path has a space and a quote"
extra_env=(CLAUDE_CONFIG_DIR="$H/my conf's")
out=$(keel setup --alias=bash,zsh 2>&1) || fail "setup failed: $out"
assert_contains "$(cat "$H/.bashrc")" "my conf"
alias_runs

finish

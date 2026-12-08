#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

line="alias claude='~/.claude/keel/claude-tmux' # added by keel setup; /keel:remove deletes this line"
tl='~'

start_case() {
  begin_case "$1"
  link="$H/.local/bin/claude-tmux"
}

expect() {
  local text=$1
  printf '%b' "${text//@@/$line}" > "$H/expected"
  same_bytes "$2" "$H/expected"
}

start_case "setup places claude-tmux in the keel folder and refreshes it on every run"
out=$(keel setup 2>&1) || fail "setup failed: $out"
cmp -s "$plugin/scripts/claude-tmux" "$CFG/keel/claude-tmux" || fail "keel's claude-tmux differs from the plugin's"
[ -x "$CFG/keel/claude-tmux" ] || fail "keel's claude-tmux is not executable"
printf 'stale\n' > "$CFG/keel/claude-tmux"
out=$(keel setup 2>&1) || fail "second setup failed: $out"
cmp -s "$plugin/scripts/claude-tmux" "$CFG/keel/claude-tmux" || fail "setup did not refresh claude-tmux"
assert_missing "$H/.local"
assert_missing "$H/.bashrc"
assert_missing "$H/.zshrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_keel_removed "$CFG/keel"

start_case "setup --launcher links ~/.local/bin/claude-tmux to keel's copy, and remove deletes the link and the folders keel made"
out=$(keel setup --launcher 2>&1) || fail "setup failed: $out"
assert_contains "$out" "$tl/.local/bin/claude-tmux"
assert_eq "$(readlink "$link")" "$CFG/keel/claude-tmux" "link target"
assert_contains "$(scrubbed "$link" --version 2>&1)" "2.1.300 (Claude Code)"
out=$(keel setup --launcher 2>&1) || fail "repeat setup failed: $out"
assert_eq "$(readlink "$link")" "$CFG/keel/claude-tmux" "link target after a repeat setup"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_contains "$out" "$tl/.local/bin/claude-tmux"
assert_missing "$H/.local"
assert_keel_removed "$CFG/keel"

start_case "remove keeps a ~/.local/bin that was there before"
mkdir -p "$H/.local/bin"
: > "$H/.local/bin/other"
out=$(keel setup --launcher 2>&1) || fail "setup failed: $out"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$link"
[ -f "$H/.local/bin/other" ] || fail "remove deleted a file it did not make"

start_case "setup --launcher never replaces a claude-tmux that is not keel's, and then changes nothing"
mkdir -p "$H/.local/bin"
printf 'mine\n' > "$link"
write_json "$CFG/settings.json" '{"theme":"dark"}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup --launcher 2>&1) && fail "setup replaced a claude-tmux that is not keel's"
assert_contains "$out" "not keel's"
assert_contains "$out" "Fix:"
assert_eq "$(cat "$link")" "mine" "the user's claude-tmux"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_missing "$CFG/keel"
rm "$link"
ln -s /bin/sh "$link"
out=$(keel setup --launcher 2>&1) && fail "setup replaced a link that is not keel's"
assert_contains "$out" "not keel's"
assert_eq "$(readlink "$link")" "/bin/sh" "the user's link"

start_case "remove leaves a claude-tmux link that the user pointed elsewhere, and says so"
out=$(keel setup --launcher 2>&1) || fail "setup failed: $out"
rm "$link"
ln -s "$H/elsewhere" "$link"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_eq "$(readlink "$link")" "$H/elsewhere" "the user's link"
assert_contains "$out" "left it"
assert_keel_removed "$CFG/keel"

start_case "a relative link to keel's copy counts as keel's, and remove deletes it instead of leaving it dangling"
out=$(keel setup 2>&1) || fail "setup failed: $out"
mkdir -p "$H/.local/bin"
ln -s ../../.claude/keel/claude-tmux "$link"
out=$(keel setup --launcher 2>&1) || fail "setup refused a link to keel's own copy: $out"
assert_eq "$(readlink "$link")" "../../.claude/keel/claude-tmux" "the relative link"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$link"
assert_keel_removed "$CFG/keel"
out=$(keel setup 2>&1) || fail "setup failed: $out"
ln -s ../../.claude/keel/claude-tmux "$link"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$link"
[ -d "$H/.local/bin" ] || fail "remove deleted a ~/.local/bin it did not make"

start_case "a link to a separate hard link of keel's copy is the user's, and remove leaves it"
out=$(keel setup 2>&1) || fail "setup failed: $out"
mkdir -p "$H/.local/bin"
ln "$CFG/keel/claude-tmux" "$H/twin"
ln -s "$H/twin" "$link"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_eq "$(readlink "$link")" "$H/twin" "the user's link"
assert_keel_removed "$CFG/keel"

start_case "after ~/.local/bin is pointed at another folder, remove still deletes the link setup made"
mkdir -p "$H/bin-a" "$H/bin-b" "$H/.local"
ln -s "$H/bin-a" "$H/.local/bin"
out=$(keel setup --launcher 2>&1) || fail "setup failed: $out"
[ -L "$H/bin-a/claude-tmux" ] || fail "setup made no link in the folder ~/.local/bin points at"
rm "$H/.local/bin"
ln -s "$H/bin-b" "$H/.local/bin"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$H/bin-a/claude-tmux"
assert_keel_removed "$CFG/keel"

start_case "remove deletes only the folder setup made, also after ~/.local is pointed elsewhere"
mkdir -p "$H/local-a" "$H/local-b/bin"
ln -s "$H/local-a" "$H/.local"
out=$(keel setup --launcher 2>&1) || fail "setup failed: $out"
[ -L "$H/local-a/bin/claude-tmux" ] || fail "setup made no link in the folder ~/.local points at"
rm "$H/.local"
ln -s "$H/local-b" "$H/.local"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$H/local-a/bin"
[ -d "$H/local-b/bin" ] || fail "remove deleted an empty ~/.local/bin that the user made"
assert_keel_removed "$CFG/keel"

start_case "remove leaves a folder it did not make after the ~/.local that setup made is replaced by a link"
out=$(keel setup --launcher 2>&1) || fail "setup failed: $out"
mv "$H/.local" "$H/moved"
mkdir -p "$H/other/bin"
ln -s other "$H/.local"
out=$(keel remove 2>&1) || fail "remove failed: $out"
[ -d "$H/other/bin" ] || fail "remove deleted an empty folder the user made, reached through the new ~/.local link"
[ -L "$H/.local" ] || fail "remove deleted the user's ~/.local link"

start_case "a folder that appears at the link path while setup links it is left alone"
raced_setup() {
  eval 'mkdir() { command mkdir "$@" || return; case $* in *"/.local/bin") [ -e "$link" ] || command mkdir "$link" ;; esac; }'
  cmd_setup --launcher
}
out=$(steps raced_setup 2>&1) && fail "setup claimed the link while a folder took its place"
assert_contains "$out" "Fix:"
if [ ! -d "$link" ] || [ -L "$link" ]; then
  fail "the folder at the link path was replaced"
fi
assert_missing "$link/claude-tmux"
assert_eq "$(jq -c '.launcher' "$CFG/keel/state.json")" "null" "launcher record"

start_case "setup says how to put ~/.local/bin on PATH when it is not there"
out=$(keel setup --launcher 2>&1) || fail "setup failed: $out"
assert_contains "$out" 'export PATH="$HOME/.local/bin:$PATH"'
extra_env=(PATH="$H/.local/bin:$PATH")
out=$(keel setup --launcher 2>&1) || fail "setup with ~/.local/bin on PATH failed: $out"
assert_not_contains "$out" 'export PATH='

start_case "setup --alias=bash appends one marked line, a second setup adds nothing, and remove gives the file back byte for byte"
printf 'export A=1\n# my end\n' > "$H/.bashrc"
chmod 640 "$H/.bashrc"
cp -p "$H/.bashrc" "$H/start"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
assert_contains "$out" "$tl/.bashrc"
expect 'export A=1\n# my end\n@@\n' "$H/.bashrc"
assert_mode "$H/.bashrc" 0640
out=$(keel setup --alias=bash 2>&1) || fail "second setup failed: $out"
out=$(keel setup 2>&1) || fail "setup without the option failed: $out"
expect 'export A=1\n# my end\n@@\n' "$H/.bashrc"
assert_missing "$H/.zshrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_contains "$out" "$tl/.bashrc"
same_bytes "$H/.bashrc" "$H/start"
assert_mode "$H/.bashrc" 0640
assert_keel_removed "$CFG/keel"

start_case "an rc file without a final newline keeps its last line whole and gets it back unchanged"
printf 'export A=1' > "$H/.bashrc"
cp "$H/.bashrc" "$H/start"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
expect 'export A=1\n@@\n' "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
same_bytes "$H/.bashrc" "$H/start"

start_case "a symlinked rc file stays a symlink, keel writes through it, and its mode stays"
mkdir -p "$H/dotfiles"
printf 'x\n' > "$H/dotfiles/zshrc"
chmod 600 "$H/dotfiles/zshrc"
ln -s dotfiles/zshrc "$H/.zshrc"
out=$(keel setup --alias=zsh 2>&1) || fail "setup failed: $out"
[ -L "$H/.zshrc" ] || fail "$tl/.zshrc is no longer a symlink"
assert_eq "$(readlink "$H/.zshrc")" "dotfiles/zshrc" "link target"
expect 'x\n@@\n' "$H/dotfiles/zshrc"
assert_mode "$H/dotfiles/zshrc" 0600
out=$(keel remove 2>&1) || fail "remove failed: $out"
[ -L "$H/.zshrc" ] || fail "$tl/.zshrc is no longer a symlink after remove"
assert_eq "$(readlink "$H/.zshrc")" "dotfiles/zshrc" "link target after remove"
expect 'x\n' "$H/dotfiles/zshrc"
assert_mode "$H/dotfiles/zshrc" 0600

start_case "after a symlinked rc file is pointed elsewhere, remove still takes keel's line out of the file it wrote"
mkdir -p "$H/dotfiles"
printf 'x\n' > "$H/dotfiles/bashrc-a"
printf 'y\n' > "$H/dotfiles/bashrc-b"
ln -s dotfiles/bashrc-a "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
expect 'x\n@@\n' "$H/dotfiles/bashrc-a"
rm "$H/.bashrc"
ln -s dotfiles/bashrc-b "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
expect 'x\n' "$H/dotfiles/bashrc-a"
expect 'y\n' "$H/dotfiles/bashrc-b"
assert_eq "$(readlink "$H/.bashrc")" "dotfiles/bashrc-b" "link target after remove"
assert_keel_removed "$CFG/keel"
rm "$H/.bashrc"
printf 'x' > "$H/dotfiles/bashrc-a"
printf 'y' > "$H/dotfiles/bashrc-b"
ln -s dotfiles/bashrc-a "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup on A failed: $out"
rm "$H/.bashrc"
ln -s dotfiles/bashrc-b "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup on B failed: $out"
expect 'y\n@@\n' "$H/dotfiles/bashrc-b"
out=$(keel remove 2>&1) || fail "remove after two setups failed: $out"
expect 'x' "$H/dotfiles/bashrc-a"
expect 'y' "$H/dotfiles/bashrc-b"
assert_keel_removed "$CFG/keel"

start_case "what keel did to the file a symlink pointed at is not applied to the file it points at now"
mkdir -p "$H/dotfiles"
printf 'x' > "$H/dotfiles/bashrc-a"
ln -s dotfiles/bashrc-a "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
expect 'x\n@@\n' "$H/dotfiles/bashrc-a"
printf 'q\n%s\n' "$line" > "$H/dotfiles/bashrc-b"
rm "$H/.bashrc"
ln -s dotfiles/bashrc-b "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
expect 'x' "$H/dotfiles/bashrc-a"
expect 'q\n' "$H/dotfiles/bashrc-b"
rm "$H/.bashrc" "$H/dotfiles/bashrc-a"
ln -s dotfiles/bashrc-a "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup creating the target failed: $out"
expect '@@\n' "$H/dotfiles/bashrc-a"
printf '%s\n' "$line" > "$H/dotfiles/bashrc-b"
rm "$H/.bashrc"
ln -s dotfiles/bashrc-b "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove after a created target failed: $out"
assert_missing "$H/dotfiles/bashrc-a"
[ -f "$H/dotfiles/bashrc-b" ] || fail "remove deleted a file keel did not create"
expect '' "$H/dotfiles/bashrc-b"
assert_keel_removed "$CFG/keel"

start_case "keel creates an rc file only for a chosen shell, and remove deletes it while only keel's line is in it"
out=$(keel setup --alias=zsh 2>&1) || fail "setup failed: $out"
expect '@@\n' "$H/.zshrc"
assert_missing "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$H/.zshrc"
out=$(keel setup --alias=zsh 2>&1) || fail "second setup failed: $out"
printf 'export B=2\n' >> "$H/.zshrc"
out=$(keel remove 2>&1) || fail "second remove failed: $out"
expect 'export B=2\n' "$H/.zshrc"

start_case "a remove that keeps keel's files forgets the rc files it finished, so a file the user writes later is theirs"
out=$(keel setup --alias=zsh 2>&1) || fail "setup failed: $out"
printf "alias c='~/.claude/keel/claude-tmux'\n" > "$H/.bashrc"
out=$(keel remove 2>&1) && fail "remove deleted keel's files while ~/.bashrc still runs them"
assert_missing "$H/.zshrc"
printf '%s\n' "$line" > "$H/.zshrc"
printf '\n' > "$H/.bashrc"
out=$(keel remove 2>&1) || fail "the second remove failed: $out"
[ -f "$H/.zshrc" ] || fail "remove deleted a ~/.zshrc that the user wrote"
expect '' "$H/.zshrc"
assert_keel_removed "$CFG/keel"

start_case "remove keeps keel's files while an rc file it cannot change or read may still run them"
extra_env=(CLAUDE_CONFIG_DIR="$H/my conf's")
printf 'a\n' > "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
chmod 444 "$H/.bashrc"
out=$(keel remove 2>&1) && fail "remove deleted keel's files while ~/.bashrc still runs them"
[ -x "$H/my conf's/keel/claude-tmux" ] || fail "remove deleted the claude-tmux that the read-only ~/.bashrc runs"
chmod 000 "$H/.bashrc"
out=$(keel remove 2>&1) && fail "remove deleted keel's files while ~/.bashrc could not be read"
[ -x "$H/my conf's/keel/claude-tmux" ] || fail "remove deleted the claude-tmux while ~/.bashrc could not be read"
chmod 644 "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
expect 'a\n' "$H/.bashrc"
assert_keel_removed "$H/my conf's/keel"
extra_env=()

start_case "an rc file in a folder keel cannot enter counts as still running keel's copy"
mkdir -p "$H/zdot"
extra_env=(ZDOTDIR="$H/zdot")
out=$(keel setup --alias=zsh 2>&1) || fail "setup failed: $out"
chmod 000 "$H/zdot"
out=$(keel remove 2>&1)
status=$?
chmod 755 "$H/zdot"
[ "$status" != 0 ] || fail "remove deleted keel's files while ~/zdot/.zshrc could not be reached"
[ -x "$CFG/keel/claude-tmux" ] || fail "remove deleted the claude-tmux that the unreachable zshrc runs"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$H/zdot/.zshrc"
assert_keel_removed "$CFG/keel"
extra_env=()

start_case "a later write to a shared rc file replaces what an earlier write recorded about it"
mkdir -p "$H/dotfiles"
printf 'x' > "$H/dotfiles/shared"
ln -s dotfiles/shared "$H/.bashrc"
ln -s ./dotfiles/shared "$H/.zshrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup for bash failed: $out"
expect 'x\n@@\n' "$H/dotfiles/shared"
printf 'x\n' > "$H/dotfiles/shared"
out=$(keel setup --alias=zsh 2>&1) || fail "setup for zsh failed: $out"
expect 'x\n@@\n' "$H/dotfiles/shared"
out=$(keel remove 2>&1) || fail "remove failed: $out"
expect 'x\n' "$H/dotfiles/shared"
assert_keel_removed "$CFG/keel"

start_case "zsh's rc file follows ZDOTDIR, and remove finds it without ZDOTDIR"
mkdir -p "$H/zdot"
extra_env=(ZDOTDIR="$H/zdot")
out=$(keel setup --alias=zsh 2>&1) || fail "setup failed: $out"
expect '@@\n' "$H/zdot/.zshrc"
assert_missing "$H/.zshrc"
extra_env=()
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$H/zdot/.zshrc"

start_case "lines added after keel's line stay when remove deletes it"
printf 'a\n' > "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
printf 'b\n' >> "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
expect 'a\nb\n' "$H/.bashrc"
printf 'a' > "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup on a file without a final newline failed: $out"
printf 'b\n' >> "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
expect 'a\nb\n' "$H/.bashrc"
printf 'a' > "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup on a file without a final newline failed: $out"
printf 'a\nb\n%s\n' "$line" > "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove failed: $out"
expect 'a\nb\n' "$H/.bashrc"

start_case "an alias line the user changed stays, and keel keeps the copy it still runs"
printf 'a\n' > "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
printf "a\nalias claude='~/.claude/keel/claude-tmux --model opus'\n" > "$H/.bashrc"
cp "$H/.bashrc" "$H/start"
out=$(keel remove 2>&1) && fail "remove deleted keel's files while ~/.bashrc still runs them"
assert_contains "$out" "$tl/.bashrc"
assert_contains "$out" "Fix:"
same_bytes "$H/.bashrc" "$H/start"
[ -x "$CFG/keel/claude-tmux" ] || fail "remove deleted the claude-tmux that ~/.bashrc runs"
printf 'a\n' > "$H/.bashrc"
out=$(keel remove 2>&1) || fail "remove after the line was gone failed: $out"
assert_keel_removed "$CFG/keel"

start_case "an edited alias line keeps its record, so a later remove from another environment still keeps the copy"
mkdir -p "$H/zdot"
extra_env=(ZDOTDIR="$H/zdot")
out=$(keel setup --alias=zsh 2>&1) || fail "setup failed: $out"
printf "alias claude='~/.claude/keel/claude-tmux --model opus'\n" > "$H/zdot/.zshrc"
out=$(keel remove 2>&1) && fail "remove deleted keel's files while the zshrc still runs them"
extra_env=()
out=$(keel remove 2>&1) && fail "a remove without ZDOTDIR deleted the copy the edited line still runs"
assert_contains "$out" "$tl/zdot/.zshrc"
[ -x "$CFG/keel/claude-tmux" ] || fail "remove deleted the claude-tmux that the zshrc runs"
printf '\n' > "$H/zdot/.zshrc"
out=$(keel remove 2>&1) || fail "remove after the line was gone failed: $out"
assert_keel_removed "$CFG/keel"

start_case "a second setup adds no line next to a marked line that was edited, and says how to fix it"
printf 'a\n' > "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
edited="alias claude='~/.claude/keel/claude-tmux --model opus' # added by keel setup; /keel:remove deletes this line"
for changed in "$edited" "$line$(printf '\r')"; do
  printf 'a\n%s\n' "$changed" > "$H/.bashrc"
  cp "$H/.bashrc" "$H/start"
  out=$(keel setup --alias=bash 2>&1) && fail "setup succeeded next to an edited keel line"
  assert_contains "$out" "marked by keel"
  assert_contains "$out" "Fix:"
  same_bytes "$H/.bashrc" "$H/start"
  out=$(keel check 2>&1) || fail "check failed: $out"
  assert_contains "$out" "alias bash: unavailable"
done

start_case "setup does not append to an rc file that has other hard links, and says why"
printf 'a\n' > "$H/.bashrc"
ln "$H/.bashrc" "$H/bashrc-twin"
cp "$H/.bashrc" "$H/start"
out=$(keel setup --alias=bash 2>&1) && fail "setup appended to a file with hard links"
assert_contains "$out" "hard link"
assert_contains "$out" "Fix:"
same_bytes "$H/.bashrc" "$H/start"

start_case "an rc file changed between keel's read and write keeps that change"
printf 'a\n' > "$H/.bashrc"
append_once() {
  if [ ! -e "$H/gap-done" ]; then
    : > "$H/gap-done"
    printf '%b' "$1" >> "$H/.bashrc"
  fi
}
setup_with_gap() {
  wrap_before rc_write "append_once 'export X=1'"
  cmd_setup --alias=bash
}
out=$(steps setup_with_gap 2>&1) || fail "setup with an edit in the gap failed: $out"
expect 'a\nexport X=1\n@@\n' "$H/.bashrc"
rm -f "$H/gap-done"
remove_with_gap() {
  wrap_before rc_write "append_once 'export Y=2\n'"
  cmd_remove
}
out=$(steps remove_with_gap 2>&1) || fail "remove with an edit in the gap failed: $out"
expect 'a\nexport X=1\nexport Y=2\n' "$H/.bashrc"

start_case "an rc file changed right after keel's last check is caught by the append itself"
printf 'a\n' > "$H/.bashrc"
late_change() {
  wrap_after rc_unchanged "append_once 'export Z=1'"
  cmd_setup --alias=bash
}
out=$(steps late_change 2>&1) || fail "setup with a late change failed: $out"
expect 'a\nexport Z=1\n@@\n' "$H/.bashrc"

start_case "an rc file that loses its final newline after keel's last check never gets keel's line joined to its last line"
printf 'a\n' > "$H/.bashrc"
same_size_change() {
  wrap_after rc_unchanged "[ -e '$H/gap-done' ] || { : > '$H/gap-done'; printf 'ab' > '$H/.bashrc'; }"
  cmd_setup --alias=bash
}
out=$(steps same_size_change 2>&1) || fail "setup with a same-size change failed: $out"
expect 'ab\n@@\n' "$H/.bashrc"

start_case "a short write is taken back, so the rc file keeps no part of keel's line"
head -c 999 /dev/zero | tr '\0' '#' > "$H/.bashrc"
printf '\n' >> "$H/.bashrc"
cp "$H/.bashrc" "$H/start"
mkdir -p "$H/disk-full"
printf '%s\n' 'import errno, os' 'real_write, writes = os.write, []' 'def half_then_full(fd, data):' \
  '    writes.append(fd)' '    if len(writes) > 1:' '        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))' \
  '    return real_write(fd, bytes(data)[:len(data) // 2])' 'os.write = half_then_full' \
  > "$H/disk-full/sitecustomize.py"
disk_fills_up() {
  wrap_before rc_write "export PYTHONPATH='$H/disk-full'"
  cmd_setup --alias=bash
}
out=$(steps disk_fills_up 2>&1) && fail "setup claimed success after a short write"
assert_contains "$out" "Fix:"
same_bytes "$H/.bashrc" "$H/start"
assert_eq "$(jq -c '.rc' "$CFG/keel/state.json")" "[]" "rc records after the short write"

start_case "an rc file swapped for a hard-linked twin after keel's last check gets nothing"
printf 'a\n' > "$H/.bashrc"
swap_for_twin() {
  wrap_after rc_unchanged "[ -e '$H/gap-done' ] || { : > '$H/gap-done'; cp '$H/.bashrc' '$H/twin'; rm '$H/.bashrc'; ln '$H/twin' '$H/.bashrc'; }"
  cmd_setup --alias=bash
}
out=$(steps swap_for_twin 2>&1) && fail "setup appended to an rc file that got other hard links"
assert_contains "$out" "hard link"
expect 'a\n' "$H/twin"

start_case "an rc file that gets another hard link after keel's last check gets nothing"
printf 'a\n' > "$H/.bashrc"
link_after_check() {
  wrap_after rc_unchanged "[ -e '$H/gap-done' ] || { : > '$H/gap-done'; ln '$H/.bashrc' '$H/second'; }"
  cmd_setup --alias=bash
}
out=$(steps link_after_check 2>&1) && fail "setup appended to an rc file that got another hard link"
assert_contains "$out" "hard link"
expect 'a\n' "$H/second"

start_case "setup stops with a message when the rc file changes in the gap twice, and nothing of keel's is in it"
printf 'a\n' > "$H/.bashrc"
append_always() {
  printf 'n\n' >> "$H/.bashrc"
}
always_busy() {
  wrap_before rc_write append_always
  cmd_setup --alias=bash
}
out=$(steps always_busy 2>&1) && fail "setup claimed success while ~/.bashrc kept changing"
assert_contains "$out" "twice in a row"
assert_contains "$out" "Fix:"
expect 'a\nn\nn\n' "$H/.bashrc"
assert_eq "$(jq -c '.rc' "$CFG/keel/state.json")" "[]" "rc records after the stop"

start_case "remove does not rewrite an rc file that has other hard links, and says how to finish by hand"
printf 'a\n' > "$H/.bashrc"
out=$(keel setup --alias=bash 2>&1) || fail "setup failed: $out"
ln "$H/.bashrc" "$H/bashrc-twin"
cp "$H/.bashrc" "$H/start"
out=$(keel remove 2>&1) && fail "remove rewrote a file with hard links"
assert_contains "$out" "hard link"
assert_contains "$out" "$line"
assert_contains "$out" "Fix:"
same_bytes "$H/.bashrc" "$H/start"
[ -x "$CFG/keel/claude-tmux" ] || fail "remove deleted the claude-tmux that ~/.bashrc runs"

start_case "remove.sh deletes the alias lines and the link after the plugin is uninstalled"
printf 'a\n' > "$H/.bashrc"
out=$(keel setup --launcher --alias=bash,zsh 2>&1) || fail "setup failed: $out"
expect 'a\n@@\n' "$H/.bashrc"
expect '@@\n' "$H/.zshrc"
out=$(scrubbed "$CFG/keel/remove.sh" 2>&1) || fail "remove.sh failed: $out"
expect 'a\n' "$H/.bashrc"
assert_missing "$H/.zshrc"
assert_missing "$H/.local"
assert_keel_removed "$CFG/keel"

start_case "remove deletes keel's line and link even when keel's state is gone"
printf 'a\n' > "$H/.bashrc"
out=$(keel setup --launcher --alias=bash 2>&1) || fail "setup failed: $out"
write_json "$CFG/settings.json" '{}'
rm "$CFG/keel/state.json"
out=$(keel remove 2>&1) || fail "remove without state failed: $out"
expect 'a\n' "$H/.bashrc"
assert_missing "$link"
assert_keel_removed "$CFG/keel"

start_case "check reports the launcher link and the alias lines, and what setup would do"
printf 'a\n' > "$H/.bashrc"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "launcher: can link ~/.local/bin/claude-tmux to ~/.claude/keel/claude-tmux (--launcher)"
assert_contains "$out" "alias bash: can append one line to ~/.bashrc (--alias=bash)"
assert_contains "$out" "alias zsh: can create ~/.zshrc holding only that line (--alias=zsh)"
assert_contains "$out" "alias line: $line"
assert_contains "$out" "ready: yes"
out=$(keel setup --launcher --alias=bash 2>&1) || fail "setup failed: $out"
out=$(keel check 2>&1) || fail "check after setup failed: $out"
assert_contains "$out" "launcher: linked (~/.local/bin/claude-tmux -> ~/.claude/keel/claude-tmux)"
assert_contains "$out" "alias bash: already in ~/.bashrc"
rm "$link"
printf 'mine\n' > "$link"
out=$(keel check 2>&1) || fail "check with a foreign claude-tmux failed: $out"
assert_contains "$out" "launcher: unavailable"
assert_contains "$out" "Fix:"
assert_not_contains "$out" "blocked"
assert_contains "$out" "ready: yes"

start_case "setup refuses shells it does not know, and changes nothing"
for arg in --alias=fish --alias= --alias --alias=bash,fish "--alias=*"; do
  out=$(keel setup "$arg" 2>&1) && fail "setup accepted $arg"
  assert_contains "$out" "--alias"
  assert_contains "$out" "bash"
done
assert_missing "$CFG/keel"
assert_missing "$CFG/settings.json"

finish

#!/bin/bash
set -eu

fail() {
  echo "e2e: FAIL: $*" >&2
  exit 1
}

root=$(cd "$(dirname "$0")/.." && pwd)
. "$root/tests/readme.sh"
plugin_src="$root/plugins/keel"
readme="$root/README.md"
remove_doc="$root/docs/remove.md"
claude_bin=$(command -v claude) || fail "claude is not on PATH"
for tool in git jq cmp cksum python3; do
  command -v "$tool" >/dev/null || fail "$tool is not on PATH"
done

real_part() {
  if [ -f "$1" ]; then
    printf '%s %s\n' "$1" "$(jq -c "$2" "$1" 2>/dev/null || cksum < "$1")"
  else
    printf '%s absent\n' "$1"
  fi
}

real_state() {
  for dir in "$HOME/.claude" "${CLAUDE_CONFIG_DIR:-}"; do
    [ -n "$dir" ] || continue
    real_part "$dir/settings.json" '[.statusLine, .autoCompactWindow, .enabledPlugins["keel@keel"], .extraKnownMarketplaces.keel, .pluginConfigs["keel@keel"]]'
    real_part "$dir/plugins/installed_plugins.json" '.plugins["keel@keel"]'
    real_part "$dir/plugins/known_marketplaces.json" '.keel | if . then del(.lastUpdated) else . end'
    find "$dir/keel" 2>/dev/null | LC_ALL=C sort | cksum
  done
  for f in .bashrc .zshrc .local/bin/claude-tmux; do
    if [ -e "$HOME/$f" ] || [ -L "$HOME/$f" ]; then
      printf '%s %s\n' "$HOME/$f" "$(cksum < "$HOME/$f" 2>/dev/null || echo link)"
    else
      printf '%s absent\n' "$HOME/$f"
    fi
  done
}
real_before=$(real_state)

work=$(mktemp -d "${TMPDIR:-/tmp}/keel-e2e.XXXXXX")
work=$(cd "$work" && pwd -P)
trap 'cd / && rm -rf "$work"' EXIT
mkdir -p "$work/project"
cd "$work/project"

repo_slug=$(jq -r .repository "$plugin_src/.claude-plugin/plugin.json")
repo_slug=${repo_slug#https://github.com/}

install_line=$(readme_sh_block "$readme" Install 1)
[ -n "$install_line" ] || fail "README.md has no sh block under '## Install'"
[ "$(printf '%s\n' "$install_line" | wc -l | tr -d ' ')" = 1 ] || fail "the README's install block is not one line: $install_line"
read -r -a install_words <<EOF
$install_line
EOF
case "${install_words[0]} ${install_words[1]} ${install_words[2]}" in
  "claude plugin install") ;;
  *) fail "the README's install line does not start with 'claude plugin install': $install_line" ;;
esac
marketplace_at=""
i=0
for word in "${install_words[@]}"; do
  [ "$word" = --marketplace ] && marketplace_at=$((i + 1))
  i=$((i + 1))
done
if [ -z "$marketplace_at" ] || [ "${install_words[marketplace_at]:-}" != "$repo_slug" ]; then
  fail "the README's install line does not name the marketplace $repo_slug (from plugin.json): $install_line"
fi

offline_line=$(readme_sh_block "$remove_doc" "Remove keel" 1)
case $offline_line in
  [~]/.claude/keel/remove.sh) ;;
  *) fail "the first sh block in docs/remove.md is '$offline_line', expected the path of remove.sh in ~/.claude/keel" ;;
esac
cli_lines=$(readme_sh_block "$remove_doc" "Remove keel" 2)
uninstall_line=$(printf '%s\n' "$cli_lines" | sed -n 1p)
marketplace_line=$(printf '%s\n' "$cli_lines" | sed -n 2p)
case "$(printf '%s\n' "$cli_lines" | wc -l | tr -d ' ')|$uninstall_line|$marketplace_line" in
  "2|claude plugin uninstall "*"|claude plugin marketplace remove "*) ;;
  *) fail "the second sh block in docs/remove.md is not 'claude plugin uninstall …' then 'claude plugin marketplace remove …': $cli_lines" ;;
esac
readme_section "$remove_doc" "Remove keel" | grep -q '`/keel:remove`' || fail "docs/remove.md does not name /keel:remove"
custom_offline='$CLAUDE_CONFIG_DIR/keel/remove.sh'
readme_section "$remove_doc" "Remove keel" | grep -qF "with \`CLAUDE_CONFIG_DIR\` set, it is \`\"$custom_offline\"\`" \
  || fail "docs/remove.md does not name $custom_offline for a set CLAUDE_CONFIG_DIR"
readme_section "$remove_doc" "Remove keel" | grep -qF "keep the marketplace if you added it for something else" \
  || fail "docs/remove.md no longer tells readers to keep a marketplace they added for something else, which the registered-marketplace runs rely on"
readme_section "$readme" Install | grep -q '`/keel:setup`' || fail "the README's install section does not name /keel:setup"

check_cmd=$(skill_command "$plugin_src/skills/setup/SKILL.md" 1)
setup_cmd=$(skill_command "$plugin_src/skills/setup/SKILL.md" 4)
remove_cmd=$(skill_command "$plugin_src/skills/remove/SKILL.md" 1)
manual_opening=$(sed -n "s/.*begins \`\(keel's answer to [^\`]*\)\`.*/\1/p" "$plugin_src/skills/compact/SKILL.md")
[ -n "$manual_opening" ] || fail "the compact skill does not name the opening of the hook's answer"
[ "$check_cmd" = '"${CLAUDE_PLUGIN_ROOT}/scripts/keel" check' ] || fail "the setup skill's step 1 runs '$check_cmd'"
[ "$setup_cmd" = '"${CLAUDE_PLUGIN_ROOT}/scripts/keel" setup' ] || fail "the setup skill's step 4 runs '$setup_cmd'"
[ "$remove_cmd" = '"${CLAUDE_PLUGIN_ROOT}/scripts/keel" remove' ] || fail "the remove skill's step 1 runs '$remove_cmd'"

src="$work/src"
mkdir -p "$src"
cp -R "$root/.claude-plugin" "$root/plugins" "$src/"
mkdir -p "$work/home-git"
fixture_git() {
  env -i HOME="$work/home-git" PATH="$PATH" GIT_CONFIG_NOSYSTEM=1 \
    git -c init.defaultBranch=main -c core.hooksPath=/dev/null \
    -c user.name=keel-e2e -c user.email=keel-e2e@example.invalid "$@"
}
fixture_git init -q "$src"
fixture_git -C "$src" add -A
fixture_git -C "$src" commit -q -m "keel e2e"

cat > "$work/ssh" <<'EOF'
#!/bin/sh
for arg in "$@"; do last=$arg; done
exec sh -c "$last"
EOF
chmod +x "$work/ssh"

version=$(jq -r .version "$plugin_src/.claude-plugin/plugin.json")
mkdir -p "$work/home-version"
claude_version=$(env -i HOME="$work/home-version" PATH="$PATH" DISABLE_AUTOUPDATER=1 "$claude_bin" --version 2>/dev/null | head -n 1)
echo "e2e: $claude_version, keel $version"
echo "e2e: install line from README.md: $install_line"
echo "e2e: removal lines from docs/remove.md: /keel:remove ($remove_cmd) or $offline_line; $uninstall_line; $marketplace_line"

fixture="$root/tests/fixtures/statusline/worktree.json"
rendered="Opus 5.5 · high · feature-x · ⎇ worktree-feature-x
ctx 42% 84k/200k │ 5h – │ week –"
esc=$(printf '\033')
scenario_env=()

run_in() {
  run_home=$1
  shift
  env -i HOME="$run_home" PATH="$PATH" TMPDIR="$work" TERM=dumb DISABLE_AUTOUPDATER=1 LANG=C.UTF-8 \
    GIT_SSH="$work/ssh" GIT_SSH_VARIANT=ssh ${scenario_env[@]+"${scenario_env[@]}"} "$@"
}

cli() {
  run_in "$home" "$claude_bin" "$@" > "$work/cli.log" 2>&1 \
    || { cat "$work/cli.log" >&2; fail "$label: claude $* failed"; }
}

readme_cli() {
  read -r -a words <<EOF
$1
EOF
  [ "${words[0]}" = claude ] || fail "$label: documented line '$1' does not start with claude"
  echo "e2e: $label: \$ $1"
  cli "${words[@]:1}"
}

readme_install() {
  words=("${install_words[@]}")
  words[marketplace_at]=$marketplace_source
  echo "e2e: $label: \$ $install_line   (marketplace source pointed at the repo-backed copy)"
  cli "${words[@]:1}"
}

skill_run() {
  run_in "$home" CLAUDE_PLUGIN_ROOT="$install_path" /bin/bash -c "$1 \"\$@\"" keel-skill "${@:2}" > "$work/keel.log" 2>&1
}

configure() {
  printf '%s' "$1" | run_in "$home" "$claude_bin" plugin configure keel@keel --values-stdin \
    > "$work/cli.log" 2>&1 || { cat "$work/cli.log" >&2; fail "$label: claude plugin configure $1 failed"; }
}

shim_plain() {
  run_in "$home" COLUMNS=60 "$config/keel/statusline" < "$fixture" | sed "s/${esc}\\[[0-9;]*m//g"
}

expect_line() {
  out=$(jq -c --arg c "'$config/keel/statusline'" '.statusLine == ({type: "command", command: $c} + '"$1"')' "$config/settings.json")
  [ "$out" = true ] || fail "$label: $2: statusLine is $(jq -c .statusLine "$config/settings.json"), expected keel's line with $1"
  out=$(run_in "$home" "$claude_bin" doctor < /dev/null 2>&1) || true
  case $out in
    *"Invalid settings"*) fail "$label: $2: claude doctor reports invalid settings: $out" ;;
    *"Claude Code doctor"*) ;;
    *) fail "$label: $2: claude doctor printed no report: $out" ;;
  esac
}

expect_render() {
  out=$(shim_plain)
  [ "$out" = "$rendered" ] || fail "$label: $1: the shim printed '$out', expected '$rendered'"
}

expect_hint() {
  out=$(shim_plain)
  case $out in
    "keel: "*"$2"*) ;;
    *) fail "$label: $1: the shim printed '$out', expected a hint with '$2'" ;;
  esac
}

hook() {
  cmd=$(jq -r --arg e "$1" --arg m "$2" '[.hooks[$e][].hooks[].command | select(contains($m))][0] // empty' "$install_path/hooks/hooks.json")
  [ -n "$cmd" ] || fail "$label: the cached hooks.json has no $1 hook running $2"
  opts=()
  while IFS= read -r kv; do
    [ -n "$kv" ] && opts+=("$kv")
  done <<EOF
$(jq -r '(.pluginConfigs["keel@keel"].options // {}) | to_entries[] | "CLAUDE_PLUGIN_OPTION_\(.key | ascii_upcase)=\(.value)"' "$config/settings.json")
EOF
  run_in "$home" CLAUDE_PLUGIN_ROOT="$install_path" CLAUDE_PLUGIN_DATA="$work/data-$label" \
    ${opts[@]+"${opts[@]}"} /bin/sh -c "$cmd"
}

stop_payload() {
  printf '{"hook_event_name":"Stop","session_id":"%s","cwd":"%s","transcript_path":"%s","stop_hook_active":false}' \
    "$1" "$work" "$work/transcript.jsonl"
}

pins_payload() {
  printf '{"hook_event_name":"UserPromptSubmit","session_id":"%s","cwd":"%s","prompt":"#pins"}' "$1" "$work"
}

model_payload() {
  printf '{"hook_event_name":"%s","session_id":"%s","cwd":"%s","%s":"%s"}' "$1" "$2" "$work" "$3" "$4"
}

expect_family() {
  out=$(pins_payload "$3" | hook UserPromptSubmit pin.py)
  case $out in
    *"on the $1 family"*) ;;
    *) fail "$label: #pins did not name the $1 family after $2: $out" ;;
  esac
}

manual_payload() {
  printf '{"hook_event_name":"UserPromptSubmit","session_id":"%s","cwd":"%s","prompt":"/keel:compact fix x"}' "$1" "$work"
}

keel_entries() {
  find "$config/keel" -mindepth 1 -maxdepth 1 2>/dev/null | sed 's|.*/||' | LC_ALL=C sort | tr '\n' ' '
}

expect_library() {
  cmp -s "$plugin_src/pins/instructions.md" "$config/keel/pins/instructions.md" \
    || fail "$label: setup did not place the starter pin instructions.md"
  for f in "$plugin_src"/examples/pins/*.md; do
    cmp -s "$f" "$config/keel/pins/${f##*/}" || fail "$label: setup did not place the example pin ${f##*/}"
  done
  [ "$(cat "$config/keel/defaults")" = instructions ] || fail "$label: defaults after setup is '$(cat "$config/keel/defaults")'"
}

expect_pin_hook() {
  out=$(printf '{"hook_event_name":"UserPromptSubmit","session_id":"e2e-session","prompt":"#pin review\\nlook at this"}' \
    | run_in "$home" CLAUDE_PLUGIN_DATA="$work/pin-data-$label" python3 "$install_path/hooks/pin.py")
  case $out in
    *'Pin review is on'*'Review mode for this task'*) ;;
    *) fail "$label: the cached pin hook did not switch on the review pin from the library: $out" ;;
  esac
}

install_from_readme() {
  readme_install
  registry="$config/plugins/installed_plugins.json"
  [ -f "$registry" ] || fail "$label: no install registry at $registry"
  install_path=$(jq -r '.plugins["keel@keel"][0].installPath // empty' "$registry")
  case "$install_path" in
    "$config/plugins/cache/keel/keel/"*) ;;
    *) fail "$label: installPath '$install_path' is not a cached copy under $config/plugins/cache" ;;
  esac
  [ -d "$install_path" ] || fail "$label: cached copy $install_path is missing"
  [ "$(jq -r '.plugins["keel@keel"][0].version' "$registry")" = "$version" ] || fail "$label: registry version is not $version"
  jq -e '.enabledPlugins["keel@keel"] == true' "$config/settings.json" >/dev/null \
    || fail "$label: keel@keel is not enabled in $config/settings.json"
  files=0
  while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    files=$((files + 1))
    cmp -s "$plugin_src/$rel" "$install_path/$rel" || fail "$label: cached copy lacks or differs in $rel"
    if [ -x "$plugin_src/$rel" ] && [ ! -x "$install_path/$rel" ]; then
      fail "$label: cached copy of $rel lost its executable bit"
    fi
  done <<EOF
$(cd "$plugin_src" && find . -type f | sort)
EOF
  [ "$files" -gt 0 ] || fail "$label: no files found under plugins/keel"
  echo "e2e: $label: the cached copy holds all $files files of plugins/keel"
}

snapshot_start() {
  if [ -f "$config/settings.json" ]; then
    cp "$config/settings.json" "$work/$label.settings"
  else
    printf '{}' > "$work/$label.settings"
  fi
  for f in .bashrc .zshrc; do
    if [ -e "$home/$f" ]; then
      cp "$home/$f" "$work/$label$f"
    else
      rm -f "$work/$label$f"
    fi
  done
  [ -e "$home/.local" ] && start_local=1 || start_local=0
}

expect_start_state() {
  [ -f "$config/settings.json" ] || fail "$label: settings.json is gone after $1"
  jq -e -n --slurpfile a "$config/settings.json" --slurpfile s "$work/$label.settings" '
    ($a[0] | with_entries(. as $e | select(($e.key | IN("enabledPlugins", "extraKnownMarketplaces", "pluginConfigs"))
      and $e.value == {} and ($s[0] | has($e.key) | not) | not))) == $s[0]' >/dev/null \
    || fail "$label: settings after $1 $(jq -c . "$config/settings.json") differ from the start $(jq -c . "$work/$label.settings")"
  for f in .bashrc .zshrc; do
    if [ -e "$work/$label$f" ]; then
      cmp -s "$home/$f" "$work/$label$f" || fail "$label: ~/$f after $1 differs from the start"
    else
      [ ! -e "$home/$f" ] || fail "$label: $1 left a ~/$f that was not there at the start"
    fi
  done
  [ "$start_local" = 1 ] || [ ! -e "$home/.local" ] || fail "$label: $1 left a ~/.local that was not there at the start"
  [ "$(keel_entries)" = "defaults pins " ] || fail "$label: $1 left '$(keel_entries)' in $config/keel, expected only defaults and pins"
  [ "$(cat "$config/keel/pins/e2e-mine.md")" = "my own pin" ] || fail "$label: $1 did not keep the user's pin"
}

expect_marketplace() {
  registered=$(jq -r 'has("keel")' "$config/plugins/known_marketplaces.json")
  [ "$registered" = "$1" ] || fail "$label: after the removal the keel marketplace registered is $registered, expected $1"
}

remove_first() {
  skill_run "$remove_cmd" || { cat "$work/keel.log" >&2; fail "$label: /keel:remove ($remove_cmd) failed"; }
  grep -q 'Kept your pin library' "$work/keel.log" || fail "$label: remove did not say where the pins are"
  grep -q "To finish removing keel: $uninstall_line, then $marketplace_line" "$work/keel.log" \
    || fail "$label: remove did not print the next steps in docs/remove.md"
  readme_cli "$uninstall_line"
  [ "$2" = registered ] || readme_cli "$marketplace_line"
  expect_start_state "/keel:remove, then the uninstall steps in docs/remove.md"
  expect_marketplace "$([ "$2" = registered ] && echo true || echo false)"
  echo "e2e: $label: PASS ($1, $2 marketplace)"
}

uninstall_first() {
  readme_cli "$uninstall_line"
  expect_hint "after uninstall" "keel/remove.sh"
  if [ "$config" = "$home/.claude" ]; then
    shown=$offline_line
    offline="$home/${offline_line#\~/}"
  else
    shown=$custom_offline
    offline="$config${custom_offline#\$CLAUDE_CONFIG_DIR}"
  fi
  echo "e2e: $label: \$ $shown   (as $offline)"
  run_in "$home" "$offline" > "$work/keel.log" 2>&1 || { cat "$work/keel.log" >&2; fail "$label: remove.sh failed"; }
  grep -q 'Kept your pin library' "$work/keel.log" || fail "$label: remove.sh did not say where the pins are"
  [ "$2" = registered ] || readme_cli "$marketplace_line"
  expect_start_state "uninstall, then remove.sh"
  expect_marketplace "$([ "$2" = registered ] && echo true || echo false)"
  echo "e2e: $label: PASS ($1, $2 marketplace)"
}

begin() {
  label=$1
  home="$work/$1"
  config=$2
  shift 2
  scenario_env=("$@")
  mkdir -p "$home"
  bare="$work/$label.git"
  fixture_git clone -q --bare "$src" "$bare"
  marketplace_source="keel-e2e@localhost:$bare"
}

pre_register() {
  echo "e2e: $label: \$ claude plugin marketplace add <repo-backed copy>   (registered before the README's install)"
  cli plugin marketplace add "$marketplace_source"
}

own_pin() {
  printf 'my own pin' > "$config/keel/pins/e2e-mine.md"
}

shells_here=bash
if command -v zsh >/dev/null 2>&1; then
  shells_here="bash zsh"
else
  case ",${KEEL_TEST_ALLOW_MISSING:-}," in
    *,zsh,*) echo "e2e: SKIPPED: zsh is not installed and KEEL_TEST_ALLOW_MISSING=zsh allows that, so its alias run will not run" >&2 ;;
    *) fail "zsh is not installed, so the zsh alias run cannot run. Fix: install zsh (CI does), or set KEEL_TEST_ALLOW_MISSING=zsh to run the rest knowingly" ;;
  esac
fi

expect_launcher_runs() {
  out=$(run_in "$home" "$home/.local/bin/claude-tmux" --version < /dev/null 2>&1) \
    || fail "$label: $1: ~/.local/bin/claude-tmux --version failed: $out"
  [ "$out" = "$claude_version" ] || fail "$label: $1: ~/.local/bin/claude-tmux --version printed '$out', expected '$claude_version'"
  for sh in $shells_here; do
    out=$(run_in "$home" "$sh" -ic 'claude --version' < /dev/null 2>/dev/null | tail -n 1)
    [ "$out" = "$claude_version" ] || fail "$label: $1: claude --version through keel's alias in $sh printed '$out', expected '$claude_version'"
  done
}

begin remove-first-fresh "$work/remove-first-fresh/.claude"
mkdir -p "$config"
printf '{"statusLine": {"type": "command", "command": "echo e2e-old-line", "padding": 0, "refreshInterval": 30}, "theme": "dark"}\n' > "$config/settings.json"
printf 'export E2E_RC=1' > "$home/.bashrc"
snapshot_start
install_from_readme
old_path=$install_path

skill_run "$check_cmd" || { cat "$work/keel.log" >&2; fail "$label: keel check failed"; }
grep -q '^confirm: statusLine' "$work/keel.log" || fail "$label: keel check did not ask to confirm the existing statusLine"
replace_flag=$(grep -o -- '--replace-statusline=[0-9a-f]*' "$work/keel.log" | head -n 1)
[ -n "$replace_flag" ] || fail "$label: keel check printed no --replace-statusline value"
cp "$config/settings.json" "$work/before-refused.json"
if skill_run "$setup_cmd"; then
  fail "$label: setup replaced the existing statusLine without the user's yes"
fi
cmp -s "$config/settings.json" "$work/before-refused.json" || fail "$label: a refused setup changed settings.json"
alias_line="alias claude='~/.claude/keel/claude-tmux' # added by keel setup; /keel:remove deletes this line"
skill_run "$setup_cmd" "$replace_flag" --launcher --alias=bash,zsh --auto-compact-window=350000 \
  || { cat "$work/keel.log" >&2; fail "$label: setup failed"; }
cmp -s "$config/keel/remove.sh" "$plugin_src/scripts/keel" || fail "$label: remove.sh is not a copy of scripts/keel"
cmp -s "$config/keel/statusline" "$plugin_src/scripts/statusline" || fail "$label: the shim is not a copy of scripts/statusline"
cmp -s "$config/keel/claude-tmux" "$plugin_src/scripts/claude-tmux" || fail "$label: keel's claude-tmux is not a copy of scripts/claude-tmux"
[ "$(readlink "$home/.local/bin/claude-tmux")" = "$config/keel/claude-tmux" ] || fail "$label: ~/.local/bin/claude-tmux does not link to keel's copy"
[ "$(cat "$home/.bashrc")" = "export E2E_RC=1
$alias_line" ] || fail "$label: ~/.bashrc after setup is '$(cat "$home/.bashrc")'"
[ "$(cat "$home/.zshrc")" = "$alias_line" ] || fail "$label: ~/.zshrc after setup is '$(cat "$home/.zshrc")'"
[ "$(jq -c .autoCompactWindow "$config/settings.json")" = 350000 ] || fail "$label: autoCompactWindow is not 350000 after setup"
expect_line '{padding: 0, refreshInterval: 30}' "after setup over a line with padding and refreshInterval"
expect_library
expect_pin_hook
own_pin
printf 'edited starter\n' > "$config/keel/pins/instructions.md"
skill_run "$setup_cmd" || { cat "$work/keel.log" >&2; fail "$label: a repeat setup failed"; }
[ "$(cat "$config/keel/pins/instructions.md")" = "edited starter" ] || fail "$label: a repeat setup overwrote the edited instructions pin"
expect_render "after setup"
expect_launcher_runs "after setup"

cli plugin disable keel@keel
expect_hint "disabled" "keel is disabled"
cli plugin enable keel@keel
expect_render "re-enabled"
configure '{"statusline":"false"}'
expect_hint "statusline off" "status line is off"
configure '{"statusline":"true"}'
expect_render "statusline on"

printf '%s\n' '{"type":"assistant","isSidechain":false,"version":"2.1.334","message":{"model":"claude-opus-5-5","usage":{"input_tokens":2,"cache_read_input_tokens":49988,"cache_creation_input_tokens":10,"output_tokens":5}}}' \
  > "$work/transcript.jsonl"
configure '{"nudge_tokens":"30000","compaction":"false"}'
out=$(stop_payload e2e-off | hook Stop compact.py)
[ -z "$out" ] || fail "$label: the Stop hook nudged with compaction off: $out"
grep -q '^disable-model-invocation: true$' "$install_path/skills/compact/SKILL.md" \
  || fail "$label: the installed plugin has no user-only skill compact"
out=$(manual_payload e2e-off | hook UserPromptSubmit compact.py)
case $out in
  *"$manual_opening"*'switched off'*) ;;
  *) fail "$label: the installed hook did not say that compaction is off for /keel:compact: $out" ;;
esac
configure '{"compaction":"true"}'
out=$(stop_payload e2e-on | hook Stop compact.py)
case $out in
  *'"decision": "block"'*'/compact'*) ;;
  *) fail "$label: the Stop hook did not nudge at 50000 tokens with nudge_tokens 30000: $out" ;;
esac
out=$(manual_payload e2e-manual | hook UserPromptSubmit compact.py)
case $out in
  *"$manual_opening"*'/live-state/e2e-manual.md'*'/compact'*'fix x'*) ;;
  *) fail "$label: the installed hook did not attach the hand-over for /keel:compact: $out" ;;
esac
configure '{"nudge_tokens":"0"}'
[ "$(jq -c '.pluginConfigs["keel@keel"].options.nudge_tokens' "$config/settings.json")" = 0 ] \
  || fail "$label: claude plugin configure did not save nudge_tokens 0"
out=$(stop_payload e2e-zero | hook Stop compact.py)
[ -z "$out" ] || fail "$label: the Stop hook nudged at 50000 tokens with nudge_tokens 0, which should mean the default rule: $out"
configure '{"nudge_tokens_by_model":"opus=40000 sonnet=60000"}'
out=$(stop_payload e2e-family | hook Stop compact.py)
case $out in
  *'"decision": "block"'*'/compact'*) ;;
  *) fail "$label: the Stop hook did not nudge at 50000 tokens with nudge_tokens_by_model opus=40000: $out" ;;
esac
point=$(cat "$config/live-state/e2e-family.nudge-at")
[ "$point" = 40000 ] || fail "$label: the Stop hook recorded the nudge point '$point' for the status line, expected 40000"
configure '{"nudge_tokens_by_model":"0"}'
[ "$(jq -r '.pluginConfigs["keel@keel"].options.nudge_tokens_by_model' "$config/settings.json")" = 0 ] \
  || fail "$label: claude plugin configure did not save nudge_tokens_by_model 0"
out=$(stop_payload e2e-family-zero | hook Stop compact.py)
[ -z "$out" ] || fail "$label: the Stop hook nudged at 50000 tokens with nudge_tokens_by_model 0, which should mean no entries: $out"
configure '{"pins":"false"}'
out=$(pins_payload e2e-pins-off | hook UserPromptSubmit pin.py)
[ -z "$out" ] || fail "$label: the pin hook answered #pins with pins off: $out"
configure '{"pins":"true"}'
out=$(pins_payload e2e-pins-on | hook UserPromptSubmit pin.py)
case $out in
  *'"decision": "block"'*'e2e-mine (off)'*'review (off)'*) ;;
  *) fail "$label: the pin hook did not list the library for #pins with pins on: $out" ;;
esac
[ -f "$install_path/hooks/model_family.py" ] || fail "$label: the installed hooks folder has no model_family.py"
out=$(model_payload PostModelSwitch e2e-model to_model claude-opus-5-6 | hook PostModelSwitch pin.py)
[ -z "$out" ] || fail "$label: the pin hook printed something on a model switch: $out"
expect_family opus "a model switch" e2e-model
out=$(model_payload Stop e2e-turn model claude-sonnet-5-6 | hook Stop pin.py)
[ -z "$out" ] || fail "$label: the pin hook printed something at the end of a turn: $out"
expect_family sonnet "the end of a turn" e2e-turn
echo "e2e: $label: the installed pin hook learns the model from a switch and from the end of a turn"
echo "e2e: $label: each part switched off and on again (disable, statusline, compaction, pins)"

new_version="$version-e2e.1"
jq --arg v "$new_version" '.version = $v' "$src/plugins/keel/.claude-plugin/plugin.json" > "$work/plugin.json"
mv "$work/plugin.json" "$src/plugins/keel/.claude-plugin/plugin.json"
fixture_git -C "$src" commit -q -a -m "keel e2e update"
fixture_git -C "$src" push -q "$bare" HEAD:main
fixture_git -C "$src" reset -q --hard HEAD~1
cli plugin marketplace update keel
cli plugin update keel@keel
install_path=$(jq -r '.plugins["keel@keel"][0].installPath' "$registry")
if [ "$install_path" = "$old_path" ] || [ ! -d "$install_path" ]; then
  fail "$label: the update did not install a new cached copy"
fi
rm -rf "$old_path"
expect_render "after an update deleted the old cached copy"
expect_launcher_runs "after an update deleted the old cached copy"
remove_first remove-first fresh

begin uninstall-first-fresh "$work/uninstall-first-fresh/cfg" CLAUDE_CONFIG_DIR="$work/uninstall-first-fresh/cfg"
snapshot_start
install_from_readme
[ ! -e "$home/.claude/plugins" ] || fail "$label: plugins were written outside CLAUDE_CONFIG_DIR"
skill_run "$setup_cmd" --launcher --alias=bash || { cat "$work/keel.log" >&2; fail "$label: setup failed"; }
expect_render "after setup in CLAUDE_CONFIG_DIR"
expect_library
expect_pin_hook
own_pin
[ "$(cat "$home/.bashrc")" = "alias claude='~/cfg/keel/claude-tmux' # added by keel setup; /keel:remove deletes this line" ] \
  || fail "$label: ~/.bashrc after setup is '$(cat "$home/.bashrc")'"
uninstall_first uninstall-first fresh

begin remove-first-registered "$work/remove-first-registered/.claude"
mkdir -p "$config"
printf '{"env": {"E2E_ONLY": "1"}}\n' > "$config/settings.json"
printf 'export E2E_RC=1\n' > "$home/.bashrc"
pre_register
snapshot_start
install_from_readme
skill_run "$setup_cmd" --alias=bash || { cat "$work/keel.log" >&2; fail "$label: setup failed"; }
expect_line '{refreshInterval: 60}' "after setup without a statusLine before"
expect_render "after setup"
own_pin
remove_first remove-first registered

begin uninstall-first-registered "$work/uninstall-first-registered/.claude"
pre_register
snapshot_start
install_from_readme
skill_run "$setup_cmd" --launcher --auto-compact-window=200000 || { cat "$work/keel.log" >&2; fail "$label: setup failed"; }
expect_render "after setup"
own_pin
uninstall_first uninstall-first registered

[ "$(real_state)" = "$real_before" ] || fail "the real Claude config or rc files changed during the run"
echo "e2e: PASS"

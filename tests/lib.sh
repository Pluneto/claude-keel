#!/bin/bash

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
plugin="$root/plugins/keel"
export keel_bin="$plugin/scripts/keel"
export shim_src="$plugin/scripts/statusline"
export renderer="$plugin/scripts/render-statusline.sh"
export fixtures="$root/tests/fixtures"

scratch=$(mktemp -d "${TMPDIR:-/tmp}/keel-test.XXXXXX")
scratch=$(cd "$scratch" && pwd -P)
trap 'rm -rf "$scratch"' EXIT

stub_bin="$scratch/stub-bin"
mkdir -p "$stub_bin"
cat > "$stub_bin/claude" <<'EOF'
#!/bin/sh
if [ "${1:-}" = "--version" ]; then
  cat "$KEEL_TEST_CLAUDE_VERSION_FILE" 2>/dev/null
  exit 0
fi
exit 1
EOF
chmod +x "$stub_bin/claude"
PATH="$stub_bin:$PATH"

failures=0
cases=0
case_name=""
extra_env=()

begin_case() {
  case_name=$1
  cases=$((cases + 1))
  extra_env=()
  H="$scratch/case$cases/home"
  CFG="$H/.claude"
  mkdir -p "$CFG"
  printf '2.1.300 (Claude Code)\n' > "$scratch/case$cases/claude-version"
  version_file="$scratch/case$cases/claude-version"
}

fail() {
  echo "  FAIL [$case_name]: $*" >&2
  failures=$((failures + 1))
}

need_tool() {
  command -v "$1" >/dev/null 2>&1 && return 0
  case ",${KEEL_TEST_ALLOW_MISSING:-}," in
    *",$1,"*)
      echo "  SKIPPED: $1 is not installed and KEEL_TEST_ALLOW_MISSING=$KEEL_TEST_ALLOW_MISSING allows that, so the cases that need it did not run" >&2
      return 1
      ;;
  esac
  fail "$1 is not installed, so the cases that need it cannot run. Fix: install $1 (CI does), or set KEEL_TEST_ALLOW_MISSING=$1 to run the rest knowingly"
  return 1
}

scrubbed() {
  env -i HOME="$H" PATH="$stub_bin:$PATH" TMPDIR="$scratch" LANG=C.UTF-8 \
    KEEL_TEST_CLAUDE_VERSION_FILE="$version_file" ${extra_env[@]+"${extra_env[@]}"} "$@"
}

keel() {
  scrubbed /bin/bash "$keel_bin" "$@"
}

steps() {
  (
    for name in $(compgen -e); do
      case $name in
        PATH|HOME|TMPDIR|LANG) ;;
        *) unset "$name" 2>/dev/null ;;
      esac
    done
    export HOME="$H" TMPDIR="$scratch" LANG=C.UTF-8 KEEL_TEST_CLAUDE_VERSION_FILE="$version_file"
    for assignment in ${extra_env[@]+"${extra_env[@]}"}; do
      export "${assignment?}"
    done
    . "$(dirname "$0")/../plugins/keel/scripts/keel"
    keel_init || exit 1
    trap keel_cleanup EXIT
    "$@"
  )
}

wrap_before() {
  eval "orig_$1() $(declare -f "$1" | tail -n +2)"
  eval "$1() { $2; orig_$1 \"\$@\"; }"
}

wrap_after() {
  eval "orig_$1() $(declare -f "$1" | tail -n +2)"
  eval "$1() { orig_$1 \"\$@\" || return; $2; }"
}

same_bytes() {
  if ! cmp -s "$1" "$2"; then
    fail "$1 differs from $2: got [$(od -c "$1" 2>&1 | head -n 8)], expected [$(od -c "$2" 2>&1 | head -n 8)]"
  fi
}

replace_flag() {
  keel check 2>/dev/null | grep -o -- '--replace-statusline=[0-9a-f]*' | head -n 1
}

count_backups() {
  local n=0 f
  for f in "$1"/settings.json.bak-keel-*; do
    [ -e "$f" ] && n=$((n + 1))
  done
  printf '%s' "$n"
}

write_json() {
  mkdir -p "$(dirname "$1")"
  printf '%s\n' "$2" | jq . > "$1"
}

json_eq() {
  jq -e -n --slurpfile a "$1" --argjson b "$2" '$a[0] == $b' >/dev/null 2>&1
}

assert_json_file() {
  if ! json_eq "$1" "$2"; then
    fail "$1 is $(jq -c . "$1" 2>/dev/null || echo '<unreadable>'), expected $(printf '%s' "$2" | jq -c .)"
  fi
}

assert_same_json() {
  if ! jq -e -n --slurpfile a "$1" --slurpfile b "$2" '$a[0] == $b[0]' >/dev/null 2>&1; then
    fail "$1 ($(jq -c . "$1" 2>/dev/null)) differs from $2 ($(jq -c . "$2" 2>/dev/null))"
  fi
}

assert_contains() {
  case "$1" in
    *"$2"*) ;;
    *) fail "output lacks '$2': $1" ;;
  esac
}

assert_not_contains() {
  case "$1" in
    *"$2"*) fail "output should not contain '$2': $1" ;;
  esac
}

assert_eq() {
  [ "$1" = "$2" ] || fail "${3:-value}: got '$1', expected '$2'"
}

assert_missing() {
  if [ -e "$1" ] || [ -L "$1" ]; then
    fail "$1 should not exist"
  fi
}

assert_keel_removed() {
  local left
  left=$(find "$1" -mindepth 1 -maxdepth 1 2>/dev/null | sed 's|.*/||' | LC_ALL=C sort | tr '\n' ' ')
  case $left in
    ""|"defaults pins ") ;;
    *) fail "$1 should hold nothing but the user's pin library after remove, but holds: $left" ;;
  esac
}

assert_mode() {
  [ -n "$(find "$1" -prune -perm "$2")" ] || fail "$1 does not have mode $2"
}

assert_no_match() {
  local f
  for f in "$1"/*"$2"*; do
    if [ -e "$f" ]; then
      fail "unexpected file $f"
    fi
  done
}

strip_ansi() {
  sed "s/$(printf '\033')\\[[0-9;]*m//g"
}

finish() {
  if [ "$failures" -ne 0 ]; then
    echo "$failures failure(s) in $cases case(s)"
    exit 1
  fi
  echo "$cases case(s) passed"
}

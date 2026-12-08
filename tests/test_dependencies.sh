#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

need_tool ps || finish
base_path=$PATH

no_ps="$scratch/no-ps"
mkdir -p "$no_ps"
old_ifs=$IFS
IFS=:
for dir in $PATH; do
  for f in "$dir"/*; do
    name=${f##*/}
    [ "$name" = ps ] && continue
    if [ -f "$f" ] && [ -x "$f" ] && [ ! -e "$no_ps/$name" ]; then
      ln -s "$f" "$no_ps/$name"
    fi
  done
done
IFS=$old_ifs

os_hint() {
  ( . "$(dirname "$0")/../plugins/keel/scripts/keel"; PATH="$1"; os_install "$2" )
}

fake_system() {
  local dir="$scratch/system-$1" tool
  mkdir -p "$dir"
  printf '#!/bin/sh\necho %s\n' "$2" > "$dir/uname"
  chmod +x "$dir/uname"
  for tool in ${3:-}; do
    printf '#!/bin/sh\nexit 0\n' > "$dir/$tool"
    chmod +x "$dir/$tool"
  done
  printf '%s' "$dir"
}

begin_case "check reports ps as found and optional"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "; ps found (optional)"

begin_case "check says what a missing tmux is for and how to install it"
no_tmux="$scratch/no-tmux"
mkdir -p "$no_tmux"
for f in "$no_ps"/*; do
  ln -s "$(readlink "$f")" "$no_tmux/${f##*/}"
done
rm -f "$no_tmux/tmux"
ln -s "$(command -v ps)" "$no_tmux/ps"
extra_env=(PATH="$stub_bin:$no_tmux")
out=$(keel check 2>&1) || fail "check failed without tmux: $out"
assert_contains "$out" "tmux not found (optional: keel types /compact for you only inside tmux; install: "
assert_contains "$out" "; ps found (optional)"

begin_case "check reports a missing ps as optional, says what it is for and how to install it"
extra_env=(PATH="$stub_bin:$no_ps")
out=$(keel check 2>&1) || fail "check failed without ps: $out"
assert_contains "$out" "ps not found (optional: keel needs it to type /compact for you and to see the --autocompact flag of claude; install: "
assert_not_contains "$out" "blocked: ps"
assert_contains "$out" "ready: yes"

begin_case "setup without ps sets up and says what is missing"
extra_env=(PATH="$stub_bin:$no_ps")
out=$(keel setup 2>&1) || fail "setup failed without ps: $out"
assert_contains "$out" "keel: set up."
assert_contains "$out" "- ps is missing, so keel cannot type /compact for you or see the --autocompact flag of claude. Fix: "

begin_case "setup with ps does not mention it"
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_not_contains "$out" "ps is missing"

old_jq="$scratch/old-jq"
mkdir -p "$old_jq"
real_jq=$(command -v jq)
cat > "$old_jq/jq" <<EOF
#!/bin/sh
for arg do
  case \$arg in
    *localtime*) echo "jq: error: localtime/0 is not defined at <top-level>, line 1:" >&2; exit 3 ;;
  esac
done
exec "$real_jq" "\$@"
EOF
chmod +x "$old_jq/jq"

begin_case "check reports a jq without localtime as too old and says how to fix it"
extra_env=(PATH="$stub_bin:$old_jq:$base_path")
out=$(keel check 2>&1) && fail "check passed with a jq that is too old: $out"
assert_contains "$out" "dependencies: found jq (too old) python3 git"
assert_contains "$out" "blocked: jq is too old: keel's status line needs jq 1.6 or later. Install jq 1.6 or later and put it first on your PATH: "
assert_contains "$out" " if your package manager has that version, else https://jqlang.org/download/"
assert_contains "$out" "ready: no"

begin_case "check names the jq blocker even when that jq fails on every program"
broken_jq="$scratch/broken-jq"
mkdir -p "$broken_jq"
printf '#!/bin/sh\nexit 3\n' > "$broken_jq/jq"
chmod +x "$broken_jq/jq"
printf '{}\n' > "$CFG/settings.json"
extra_env=(PATH="$stub_bin:$broken_jq:$base_path")
out=$(keel check 2>&1) && fail "check passed with a broken jq: $out"
assert_contains "$out" "blocked: jq is too old: keel's status line needs jq 1.6 or later."
assert_contains "$out" "ready: no"
assert_not_contains "$out" "settings.json is not valid JSON"

begin_case "setup with a jq without localtime stops before changing anything"
extra_env=(PATH="$stub_bin:$old_jq:$base_path")
out=$(keel setup 2>&1) && fail "setup passed with a jq that is too old: $out"
assert_contains "$out" "setup stopped before changing anything:"
assert_contains "$out" "blocked: jq is too old: keel's status line needs jq 1.6 or later. Install jq 1.6 or later and put it first on your PATH: "
[ -e "$CFG/settings.json" ] && fail "setup wrote settings.json with a jq that is too old"
[ -e "$CFG/keel" ] && fail "setup placed keel's files with a jq that is too old"

begin_case "check with a jq that has localtime does not call it too old"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_not_contains "$out" "too old"

begin_case "the install hint for ps names each system's package"
assert_eq "$(os_hint "$(fake_system apt Linux apt-get)" ps)" "sudo apt install procps" "apt"
assert_eq "$(os_hint "$(fake_system dnf Linux dnf)" ps)" "sudo dnf install procps-ng" "dnf"
assert_eq "$(os_hint "$(fake_system pacman Linux pacman)" ps)" "sudo pacman -S procps-ng" "pacman"
assert_eq "$(os_hint "$(fake_system mac Darwin)" ps)" "ps ships with macOS as /bin/ps; restore it from a macOS update" "macOS"
assert_eq "$(os_hint "$(fake_system other Linux)" ps)" "install ps with your package manager" "other"
assert_eq "$(os_hint "$(fake_system apt Linux apt-get)" tmux)" "sudo apt install tmux" "apt tmux"

finish

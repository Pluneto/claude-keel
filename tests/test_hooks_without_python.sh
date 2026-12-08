#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

hooks_json="$plugin/hooks/hooks.json"

no_python="$scratch/no-python"
mkdir -p "$no_python"

broken_python="$scratch/broken-python"
mkdir -p "$broken_python"
cat > "$broken_python/python3" <<'EOF'
#!/bin/sh
echo "python3: cannot start" >&2
exit 1
EOF
chmod +x "$broken_python/python3"

run_hooks() {
  local label=$1 path=$2 event command out status n=0
  while IFS="$(printf '\t')" read -r event command; do
    n=$((n + 1))
    begin_case "$label: $event: $command"
    out=$(printf '{"hook_event_name":"%s","session_id":"s","transcript_path":"","cwd":"/"}' "$event" \
      | env -i HOME="$H" PATH="$path" CLAUDE_PLUGIN_ROOT="$plugin" CLAUDE_PLUGIN_DATA="$scratch/data" \
        /bin/sh -c "$command" 2>/dev/null)
    status=$?
    assert_eq "$status" 0 "exit status"
    assert_eq "$out" "" "stdout"
  done <<EOF
$(jq -r '.hooks | to_entries[] | .key as $e | .value[].hooks[] | [$e, .command] | @tsv' "$hooks_json")
EOF
  [ "$n" -ge 6 ] || fail "expected at least 6 hook commands in $hooks_json, found $n"
}

run_hooks "no python3 on PATH" "$no_python"
run_hooks "python3 fails to start" "$broken_python"

finish

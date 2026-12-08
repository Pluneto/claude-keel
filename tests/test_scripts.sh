#!/bin/bash
set -u

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root" || exit 1

fail=0
checked=0
scripts=()
while IFS= read -r f; do
  [ -f "$f" ] || continue
  case "$(head -n 1 "$f")" in
    '#!/bin/bash'|'#!/bin/sh') ;;
    *) continue ;;
  esac
  checked=$((checked + 1))
  scripts+=("$f")
  if [ ! -x "$f" ]; then
    echo "not executable: $f"
    fail=1
  fi
done <<EOF
$(git ls-files | sort)
EOF

if [ "$checked" -eq 0 ]; then
  echo "no shell scripts found"
  exit 1
fi

python3 -I -c '
import re, sys
name_then_high_byte = re.compile(rb"\$[A-Za-z_][A-Za-z0-9_]*[\x80-\xff]")
bad = 0
for f in sys.argv[1:]:
    with open(f, "rb") as h:
        for n, line in enumerate(h, 1):
            if name_then_high_byte.search(line):
                print("unbraced variable before a non-ASCII character, which bash 3.2 on macOS reads as part of the name: %s:%d" % (f, n))
                bad = 1
sys.exit(bad)
' "${scripts[@]}" || fail=1

exit "$fail"

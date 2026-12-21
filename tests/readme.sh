#!/bin/bash

readme_section() {
  awk -v want="$2" '
    /^##? / { inside = ($0 == "# " want || $0 == "## " want); next }
    inside { print }
  ' "$1"
}

readme_sh_block() {
  readme_section "$1" "$2" | awk -v want="$3" '
    {
      line = $0
      sub(/^ +/, "", line)
    }
    line ~ /^```/ {
      if (open) { open = 0; next }
      if (line == "```sh") { n++; open = 1 }
      next
    }
    open && n == want { print line }
  '
}

skill_command() {
  sed -n "s/^$2\\. Run \`\\([^\`]*\\)\`.*/\\1/p" "$1" | head -n 1
}

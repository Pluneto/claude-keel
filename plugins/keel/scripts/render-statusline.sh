#!/bin/bash
LC_ALL=C
export LC_ALL
trap '' PIPE

E=$'\033'
US=$'\037'
R="${E}[0m"
DIM="${E}[2m"
BOLD="${E}[1m"
RED="${E}[31m"
YEL="${E}[33m"
SEP=" ${DIM}│${R} "
FULL="██████████"
TRACK="░░░░░░░░░░"
CONT_LO=$'\200'
CONT_HI=$'\277'
C1_LEAD=$'\302'
C1_LO=$'\200'
C1_HI=$'\237'
TILDE='~'

hint() {
  printf '%s\n' "${DIM}keel: $1${R}" 2>/dev/null
  exit 0
}

command -v jq >/dev/null 2>&1 || hint "install jq to see the status line"

clock=${KEEL_STATUSLINE_NOW:-}
case $clock in
  *[!0-9]*) clock="" ;;
esac

config=${CLAUDE_CONFIG_DIR:-${HOME:-}/.claude}
while [ "${config%/}" != "$config" ] && [ "$config" != "/" ]; do
  config=${config%/}
done
live="$config/live-state"
settings_args=(--arg settings "")
[ -f "$config/settings.json" ] && settings_args=(--rawfile settings "$config/settings.json")

fields=$(jq -r --arg clock "$clock" "${settings_args[@]}" '
  def clean: gsub("[\u0000-\u001f\u007f-\u009f]"; "");
  def str: if type == "string" then clean else "" end;
  def num: if type == "number" then . else null end;
  def at(p): try getpath(p) catch null;
  def int: . + 0.5 | floor;
  def pad: tostring | if length < 2 then "0" + . else . end;
  def roundest($lo; $hi):
    first(1000000, 500000, 100000, 50000, 10000, 5000, 1000 | ((($lo / .) | floor) + 1) * . | select(. <= $hi));
  def window($now; $kind):
    if type == "object" and (.used_percentage | type) == "number"
      and (.resets_at | type) == "number" and .resets_at > $now
    then [ (100 - .used_percentage | int | if . < 0 then 0 elif . > 100 then 100 else . end | tostring),
           ((.resets_at - $now | floor) as $s
            | if $kind == "countdown" then
                ($s / 3600 | floor) as $h | ($s % 3600 / 60 | floor) as $m
                | if $h > 0 then "\($h)h\($m | pad)m" elif $m > 0 then "\($m)m" else "<1m" end
              else
                try ((.resets_at | localtime) as $t
                  | ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][$t[6] | floor]
                    + " " + ($t[3] | floor | pad) + ":" + ($t[4] | floor | pad))
                catch "?"
              end) ]
    else ["", ""] end;
  if type != "object" then error("not an object") else . end
  | (if $clock == "" then now | floor else $clock | tonumber end) as $now
  | (at(["model"]) | if type == "object" then . else {} end) as $m
  | ($m.id | str | sub("\\[.*\\]$"; "") | sub("@.*$"; "") | sub("^claude-"; "") | split("-")
      | map(select(length > 0 and (test("^[0-9]{8}$") | not)))) as $p
  | (if ($p | length) > 0 and ($p[0] | test("^[a-z]+$"))
     then ($p[0][:1] | ascii_upcase) + $p[0][1:] + (if ($p | length) > 1 then " " + ($p[1:] | join(".")) else "" end)
     else $m.display_name | str end) as $model
  | (at(["workspace", "current_dir"]) | str) as $wd
  | (at(["worktree", "name"]) | str) as $wt
  | (at(["context_window"]) | if type == "object" then . else {} end) as $c
  | ($c.used_percentage | num) as $raw
  | ($raw | if . == null then null else int | if . < 0 then 0 elif . > 999 then 999 else . end end) as $pct
  | ($c.context_window_size | num | if . != null and . > 0 then floor else null end) as $size
  | (try (.version | str | split(".") | map(tonumber? // -1) | length >= 3 and .[0:3] >= [2, 1, 336]) catch false) as $scaled
  | ($c.current_usage | if type == "object"
       then [.input_tokens, .cache_creation_input_tokens, .cache_read_input_tokens] | map(num // 0) | add
       else null end) as $sum
  | (if $pct == null then null
     elif $scaled then (($c.total_input_tokens | num | if . != null and . > 0 then . else null end) // $sum)
     elif $size == null then null
     else ($sum // ($pct * $size / 100)) end | if . == null or . < 0 then null else floor end) as $used
  | (if $scaled and $raw != null and $raw >= 10 and ($used // 0) > 0
     then ($used * 100 / ($raw + 0.5)) as $lo | ($used * 100 / ($raw - 0.5)) as $hi
       | [($lo | floor), ($hi | floor),
          (roundest($lo; [$hi, $size // 1000000, 1000000] | min) // null
           | if . != null and . >= 100000 then . else null end)]
     else [null, null, null] end) as $derived
  | (($settings | if . == "" then null else (try fromjson catch null) end) as $s
     | try ($s | getpath(["pluginConfigs", "keel@keel", "options", "compaction"])) catch null) as $compaction
  | [ $model,
      (at(["effort", "level"]) | str),
      (if $wd != "" then $wd else .cwd | str end),
      (if $wt != "" then $wt else at(["workspace", "git_worktree"]) | str end),
      (at(["worktree", "branch"]) | str),
      (if $pct == null then "" else $pct | tostring end),
      ($used // "" | tostring),
      (if $scaled then "" else $size // "" | tostring end),
      (if $scaled then "scaled" else "" end),
      ($derived | map(. // "" | tostring) | .[]),
      (at(["session_id"]) | str),
      ($m.id | str),
      (if $compaction == false or $compaction == "false" then "off" else "on" end),
      (at(["rate_limits", "five_hour"]) | window($now; "countdown")[]),
      (at(["rate_limits", "seven_day"]) | window($now; "day")[])
    ] | join("\u001f")' 2>/dev/null) || hint "no status data from Claude Code"
[ -n "$fields" ] || hint "no status data from Claude Code"

IFS=$US read -r model effort dir wt_name wt_branch ctx used size scaled low high pick sid model_id compaction \
  five five_when week week_when <<EOF
$fields
EOF
model=${model:-Claude}

TOK=""
tokens() {
  local n=$1 t
  if [ "$n" -ge 1000000 ]; then
    t=$(( (n + 50000) / 100000 ))
    TOK="$((t / 10))M"
    [ $((t % 10)) -gt 0 ] && TOK="$((t / 10)).$((t % 10))M"
  elif [ "$n" -ge 10000 ]; then
    TOK="$(( (n + 500) / 1000 ))k"
  elif [ "$n" -ge 1000 ]; then
    t=$(( (n + 50) / 100 ))
    TOK="$((t / 10))k"
    [ $((t % 10)) -gt 0 ] && TOK="$((t / 10)).$((t % 10))k"
  else
    TOK=$n
  fi
  return 0
}

whole() {
  case $1 in
    ""|*[!0-9]*|0*) return 1 ;;
  esac
  [ "${#1}" -le "$2" ]
}

case $sid in
  ""|[!A-Za-z0-9_-]*|*[!A-Za-z0-9_.-]*) sid="" ;;
esac

window=""
if [ -n "$scaled" ]; then
  recorded=""
  if [ -n "$sid" ] && [ -f "$live/$sid.window" ]; then
    rec_size="" rec_model="" rec_rest=""
    IFS=' ' read -r rec_size rec_model rec_rest < "$live/$sid.window" 2>/dev/null
    if whole "$rec_size" 7 && [ "$rec_size" -ge 100000 ] && [ "$rec_size" -le 1000000 ] \
      && [ -n "$model_id" ] && [ "$rec_model" = "$model_id" ] && [ -z "$rec_rest" ]; then
      recorded=$rec_size
    fi
  fi
  window=$recorded
  if [ -n "$pick" ] && ! { [ -n "$recorded" ] && [ "$recorded" -gt "$low" ] && [ "$recorded" -le "$high" ]; }; then
    window=$pick
    case $model_id in
      ""|*[[:space:]]*) ;;
      *)
        if [ -n "$sid" ] && [ "${CLAUDE_CODE_REMOTE:-}" != true ] && [ ! -d "$live/$sid.window" ]; then
          temp="$live/$sid.window.$$.tmp"
          { mkdir -p "$live" && printf '%s %s\n' "$pick" "$model_id" > "$temp" && mv -f "$temp" "$live/$sid.window"; } 2>/dev/null \
            || rm -f "$temp" 2>/dev/null
        fi
        ;;
    esac
  fi
else
  window=$size
fi

ctx_tok=""
if [ -n "$used" ]; then
  tokens "$used"
  ctx_tok=$TOK
  if [ -n "$window" ]; then
    tokens "$window"
    ctx_tok="$ctx_tok/$TOK"
  fi
fi

nudge="" tick=""
if [ "$compaction" = on ] && [ -n "$sid" ] && [ -f "$live/$sid.nudge-at" ]; then
  point="" rest=""
  IFS=' ' read -r point rest < "$live/$sid.nudge-at" 2>/dev/null
  if whole "$point" 9 && [ -z "$rest" ]; then
    tokens "$point"
    nudge=$TOK
    if [ -n "$window" ]; then
      tick=$((point * 10 / window))
      [ "$tick" -gt 9 ] && tick=9
    fi
  fi
fi

BRANCH=""
read_branch() {
  local d=$1 g="" head=""
  case $d in
    /*) ;;
    *) return 0 ;;
  esac
  while :; do
    if [ -d "$d/.git" ]; then
      g="$d/.git"
      break
    fi
    if [ -f "$d/.git" ]; then
      IFS= read -r g < "$d/.git" || g=""
      g=${g#gitdir: }
      case $g in
        "") return 0 ;;
        /*) ;;
        *) g="$d/$g" ;;
      esac
      break
    fi
    [ "$d" = "/" ] && return 0
    d=${d%/*}
    [ -n "$d" ] || d="/"
  done
  [ -f "$g/HEAD" ] || return 0
  IFS= read -r head < "$g/HEAD" || [ -n "$head" ] || return 0
  case $head in
    "ref: refs/heads/"*) BRANCH=${head#ref: refs/heads/} ;;
    *) BRANCH=${head:0:7} ;;
  esac
  BRANCH=${BRANCH//[[:cntrl:]]/}
  BRANCH=${BRANCH//${C1_LEAD}[$C1_LO-$C1_HI]/}
}
read_branch "$dir"
[ -n "$BRANCH" ] || BRANCH=$wt_branch

LEN=0
visible_len() {
  local s=${1//"$R"/}
  s=${s//"$DIM"/}
  s=${s//"$BOLD"/}
  s=${s//"$RED"/}
  s=${s//"$YEL"/}
  s=${s//[$CONT_LO-$CONT_HI]/}
  LEN=${#s}
}

SP=""
short_path() {
  local p=$1 pre="" home=${HOME:-} last rest
  while [ "${p%/}" != "$p" ] && [ "$p" != "/" ]; do
    p=${p%/}
  done
  SP=$p
  [ -n "$p" ] || return 0
  while [ "${home%/}" != "$home" ]; do
    home=${home%/}
  done
  if [ -n "$home" ]; then
    if [ "$p" = "$home" ]; then
      SP=$TILDE
      return 0
    fi
    case $p in
      "$home"/*) pre="$TILDE/" p=${p#"$home"/} ;;
    esac
  fi
  if [ -z "$pre" ]; then
    case $p in
      /*) pre="/" p=${p#/} ;;
    esac
  fi
  case $p in
    */*/*)
      last=${p##*/}
      rest=${p%/*}
      SP="${pre}…/${rest##*/}/$last"
      ;;
    *) SP="$pre$p" ;;
  esac
}

L1=""
line1() {
  L1="${BOLD}${model}${R}"
  [ -n "$effort" ] && L1="$L1 ${DIM}·${R} ${DIM}${effort}${R}"
  [ -n "$1" ] && L1="$L1 ${DIM}·${R} $1"
  if [ -n "$BRANCH" ]; then
    L1="$L1 ${DIM}·${R} ${DIM}⎇${R} $BRANCH"
    [ "$2" = wt ] && [ -n "$wt_name" ] && L1="$L1 ${DIM}(wt $wt_name)${R}"
  elif [ "$2" = wt ] && [ -n "$wt_name" ]; then
    L1="$L1 ${DIM}·${R} ${DIM}(wt $wt_name)${R}"
  fi
  return 0
}

BAR=""
bar() {
  local p=$1 e full part cells tip=""
  [ "$p" -gt 100 ] && p=100
  e=$(( (p * 80 + 50) / 100 ))
  full=$((e / 8))
  part=$((e % 8))
  case $part in
    1) tip="▏" ;;
    2) tip="▎" ;;
    3) tip="▍" ;;
    4) tip="▌" ;;
    5) tip="▋" ;;
    6) tip="▊" ;;
    7) tip="▉" ;;
  esac
  cells=$full
  [ "$part" -gt 0 ] && cells=$((full + 1))
  BAR="$2${FULL:0:full * 3}$tip$R$DIM${TRACK:0:(10 - cells) * 3}$R"
  if [ -n "$3" ] && [ "$3" -ge "$cells" ]; then
    before=$(($3 - cells))
    BAR="$2${FULL:0:full * 3}$tip$R$DIM${TRACK:0:before * 3}${R}│$DIM${TRACK:0:(9 - $3) * 3}$R"
  fi
}

MISSING=""
missing() {
  if [ "$1" = bars ]; then
    MISSING="${DIM}${TRACK} –${R}"
  else
    MISSING="${DIM}–${R}"
  fi
}

SEG=""
ctx_seg() {
  local c=""
  SEG="${DIM}ctx${R} "
  if [ -z "$ctx" ]; then
    missing "$1"
    SEG="$SEG$MISSING"
    return 0
  fi
  if [ "$ctx" -ge 85 ]; then
    c=$RED
  elif [ "$ctx" -ge 70 ]; then
    c=$YEL
  fi
  if [ "$1" = bars ]; then
    bar "$ctx" "$c" "$tick"
    SEG="$SEG$BAR "
  fi
  SEG="$SEG$c$ctx%$R"
  [ "$1" != compact ] && [ -n "$ctx_tok" ] && SEG="$SEG ${DIM}${ctx_tok}${R}"
  [ "$1" = plain ] && [ -n "$nudge" ] && SEG="$SEG ${DIM}nudge ${nudge}${R}"
  return 0
}

limit_seg() {
  local c=""
  SEG="${DIM}$2${R} "
  if [ -z "$3" ]; then
    missing "$1"
    SEG="$SEG$MISSING"
    return 0
  fi
  if [ "$3" -lt 10 ]; then
    c=$RED
  elif [ "$3" -lt 25 ]; then
    c=$YEL
  fi
  if [ "$1" = bars ]; then
    bar "$3" "$c"
    SEG="$SEG$BAR "
  fi
  SEG="$SEG$c$3%$R"
  [ "$1" != compact ] && SEG="$SEG ${DIM}left${R}"
  SEG="$SEG ${DIM}↻${R} $4"
}

L2=""
line2() {
  local label=week
  [ "$1" = compact ] && label=wk
  ctx_seg "$1"
  L2=$SEG
  limit_seg "$1" 5h "$five" "$five_when"
  L2="$L2$SEP$SEG"
  limit_seg "$1" "$label" "$week" "$week_when"
  L2="$L2$SEP$SEG"
}

cols=${COLUMNS:-}
case $cols in
  ""|*[!0-9]*) cols=200 ;;
esac
cols=${cols#"${cols%%[!0]*}"}
case ${#cols} in
  0|1|2|3|4) ;;
  *) cols=200 ;;
esac
[ -n "$cols" ] || cols=200
pad=${1:-}
case $pad in
  *[!0-9]*) pad="" ;;
esac
pad=${pad#"${pad%%[!0]*}"}
[ "${#pad}" -le 4 ] || pad=""
width=$((cols - 4 - 2 * ${pad:-0}))

short_path "$dir"
folder=${SP##*/}
[ -n "$folder" ] || folder=$SP
for step in "$SP wt" "$folder wt" "$folder -"; do
  line1 "${step% *}" "${step##* }"
  visible_len "$L1"
  [ "$LEN" -le "$width" ] && break
done

for tier in bars plain compact; do
  line2 "$tier"
  visible_len "$L2"
  [ "$LEN" -le "$width" ] && break
done

printf '%s\n%s\n' "$L1" "$L2" 2>/dev/null
exit 0

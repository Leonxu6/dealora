#!/usr/bin/env bash
# Install Dealora: an AI sales employee who works around the clock.
#
#   curl -fsSL https://raw.githubusercontent.com/Leonxu6/dealora/main/install.sh | bash
#
# (macOS and Linux; on Windows, install.ps1 does the same from PowerShell.) On a Mac without Apple's
# command line tools (git comes with them), it asks macOS to install them first and waits.
#
# Everything goes under ~/.dealora: this repository, and the agent runtime it runs on (Hermes
# Agent, pinned to the version this release is tested with) with its own data folder. An
# existing Hermes installation and its `hermes` command are left alone. It asks your language
# first and speaks it from then on; then it gets everything in place, one line each, while the
# details go to ~/.dealora/install.log; then the setup wizard asks about her model, your mailbox,
# your company and your phone, and she starts with her workbench open.
#
# Run it again to update: it moves to the latest release, keeps her company profile, her settings
# and every file you edited, and restarts her.
#
# Options:
#   --version TAG        the Dealora release to install (default: the latest release)
#   --build-workbench    build the workbench from source instead of downloading it
#   --no-start           install and set up, but do not start her
#   --yes, --set KEY=VALUE, --answers FILE, --preset NAME, --no-model, --no-mail, --no-phone
#                        passed to `dealora setup` (--yes: no questions; --set boss_language=en:
#                        the language, unasked)
#
# Environment: DEALORA_HOME (default ~/.dealora), WEBAPP_PORT, her model without questions
# (DEALORA_MODEL_PROVIDER, DEALORA_MODEL and the provider's key variable; see .env.example),
# DEALORA_REPO_URL and HERMES_REPO_URL (another place to get the code from, such as a mirror),
# DEALORA_WORKBENCH_TARBALL (a workbench bundle to use, path or URL), DEALORA_NO_ANIMATION=1 (the
# logo without its animation), NO_COLOR.
set -euo pipefail

DEALORA_HOME="${DEALORA_HOME:-$HOME/.dealora}"
DEALORA_REPO_URL="${DEALORA_REPO_URL:-https://github.com/Leonxu6/dealora.git}"
GITHUB_REPO="Leonxu6/dealora"
VERSION=""
BUILD_WORKBENCH=0
START=1
SETUP_ARGS=()
LANG_CODE=""
ASK=1
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="$2"; shift ;;
    --version=*) VERSION="${1#*=}" ;;
    --build-workbench) BUILD_WORKBENCH=1 ;;
    --no-start) START=0 ;;
    --set|--answers|--preset)
      SETUP_ARGS+=("$1" "$2")
      case "$1:$2" in --set:boss_language=*) LANG_CODE="${2#*=}" ;; esac
      shift ;;
    --set=*|--answers=*|--preset=*|--yes|--no-model|--no-key|--no-mail|--no-phone)
      SETUP_ARGS+=("$1")
      case "$1" in --set=boss_language=*) LANG_CODE="${1#--set=boss_language=}" ;; --yes) ASK=0 ;; esac ;;
    -h|--help) sed -n '2,29p' "$0" 2>/dev/null | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
has() { command -v "$1" >/dev/null 2>&1; }

case "$(uname -s)" in
  Darwin|Linux) ;;
  MINGW*|MSYS*|CYGWIN*)
    die "On Windows, install Dealora from PowerShell: irm https://raw.githubusercontent.com/Leonxu6/dealora/main/install.ps1 | iex" ;;
  *) die "Dealora installs on macOS, Linux and Windows (see the README)" ;;
esac
for tool in git curl tar openssl; do has "$tool" || die "$tool is needed"; done
mkdir -p "$DEALORA_HOME"
LOG="$DEALORA_HOME/install.log"
printf '\n=== %s install.sh %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"

# ------------------------------------------------------------------------- how it looks
# The same as employee/brand.sh, which this script cannot reach before it has downloaded it.
# >>> brand
DL_TTY=0 DL_COLOR=0 DL_TRUE=0 DL_ANIMATE=0 DL_WIDTH=80
DL_R='' DL_BOLD='' DL_DIM='' DL_ACCENT='' DL_SOFT='' DL_GREEN='' DL_RED='' DL_YELLOW=''
DL_E='' DL_LINE='' DL_PICK=0
DL_DORA=() DL_SEG=() DL_FLASH=() DL_TAG=()
DL_AT=(0 8 16 24 32 41 49 57)     # where each letter of DEALORA starts in a row of the logo
# The logo in the ANSI Shadow lettering, written in ASCII (dl_glyph turns it into box drawing).
DL_ROWS=(
  '######7 #######7 #####7 ##7      ######7 ######7  #####7 '
  '##F==##7##F====J##F==##7##|     ##F===##7##F==##7##F==##7'
  '##|  ##|#####7  #######|##|     ##|   ##|######FJ#######|'
  '##|  ##|##F==J  ##F==##|##|     ##|   ##|##F==##7##F==##|'
  '######FJ#######7##|  ##|#######7L######FJ##|  ##|##|  ##|'
  'L=====J L======JL=J  L=JL======J L=====J L=J  L=JL=J  L=J'
)
# Dora, 16 x 14 pixels: b her body, h its light edge, l its shadow, . nothing (eyes come on top).
DL_BODY=(
  '...bbbbbbbbbb...' '.bbbhhhhhhhhbbb.' '.bhhbbbbbbbbbbb.' 'bhbbbbbbbbbbbbbb'
  'bhbbbbbbbbbbbbbl' 'bhbbbbbbbbbbbbbl' 'bhbbbbbbbbbbbbbl' 'bbbbbbbbbbbbbbbl'
  'bbbbbbbbbbbbbbbl' 'bbbbbbbbbbbbbbbl' 'bbbbbbbbbbbbbbbl' '.bbbbbbbbbbbbbb.'
  '.llllllllllllll.' '...llllllllll...'
)

# What this terminal can do. Call once, before anything else here.
dl_init() {
  if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then DL_TTY=1; fi
  if [ "$DL_TTY" = 1 ] && [ -z "${NO_COLOR:-}" ]; then DL_COLOR=1; fi
  case "${COLORTERM:-}" in truecolor|24bit) DL_TRUE=1 ;; esac
  case "${TERM_PROGRAM:-}" in iTerm.app|vscode|WezTerm|ghostty) DL_TRUE=1 ;; esac
  if [ "$DL_COLOR" = 1 ] && [ -z "${DEALORA_NO_ANIMATION:-}" ] && [ -z "${CI:-}" ]; then DL_ANIMATE=1; fi
  DL_WIDTH="${COLUMNS:-}"
  if [ -z "$DL_WIDTH" ] && [ "$DL_TTY" = 1 ]; then
    DL_WIDTH="$(stty size 2>/dev/null < /dev/tty | sed -n 's/^[0-9]* \([0-9][0-9]*\)$/\1/p' || true)"
  fi
  case "$DL_WIDTH" in ''|*[!0-9]*) DL_WIDTH=80 ;; esac
  if [ "$DL_COLOR" = 1 ]; then
    DL_R=$'\033[0m' DL_BOLD=$'\033[1m' DL_DIM=$'\033[2m'
    dl_esc 38 h; DL_ACCENT="$DL_E"
    dl_esc 38 b; DL_SOFT="$DL_E"
    DL_GREEN=$'\033[32m' DL_RED=$'\033[31m' DL_YELLOW=$'\033[33m'
  fi
}

# DL_E: the escape for one of her colours, as foreground (38) or background (48).
dl_esc() {
  local rgb n
  case "$2" in
    b) rgb='110;112;246' n=63 ;;     # indigo: her body
    h) rgb='163;165;255' n=147 ;;    # its light edge
    l) rgb='77;75;208' n=62 ;;       # its shadow
    d) rgb='53;50;146' n=60 ;;       # the logo's shadow
    w) rgb='255;255;255' n=231 ;;    # her eyes, and a letter as it lights up
    *) rgb='126;231;255' n=117 ;;    # c: cyan
  esac
  if [ "$DL_TRUE" = 1 ]; then DL_E=$'\033['"$1;2;${rgb}m"; else DL_E=$'\033['"$1;5;${n}m"; fi
}

# DL_E: the logo's colour at column $1 (of 57): lavender, then indigo, then cyan.
dl_shade() {
  local col="$1" r g b
  if [ "$DL_TRUE" = 1 ]; then
    if [ "$col" -lt 28 ]; then
      r=$((163 - 53 * col / 28)) g=$((165 - 53 * col / 28)) b=$((255 - 9 * col / 28))
    else
      r=$((110 + 16 * (col - 28) / 28)) g=$((112 + 119 * (col - 28) / 28)) b=$((246 + 9 * (col - 28) / 28))
    fi
    DL_E=$'\033['"38;2;$r;$g;${b}m"
  else
    local steps=(147 147 141 105 105 69 69 75 75 81 117 117)
    DL_E=$'\033['"38;5;${steps[$((col * 12 / 57))]}m"
  fi
}

# DL_E: one character of the logo's ASCII spelling, drawn.
dl_glyph() {
  case "$1" in
    '#') DL_E='█' ;; '=') DL_E='═' ;; '|') DL_E='║' ;; 7) DL_E='╗' ;;
    F) DL_E='╔' ;; J) DL_E='╝' ;; L) DL_E='╚' ;; *) DL_E=' ' ;;
  esac
}

# DL_DORA: her seven lines, with her eyes open, shut, or looking right (at the logo).
dl_dora() {
  local eyes="$1" rows=() y x c top bottom t b fg line
  for ((y = 0; y < 14; y++)); do rows[y]="${DL_BODY[y]}"; done
  case "$eyes" in
    shut) for x in 4 5 10 11; do rows[7]="${rows[7]:0:x}w${rows[7]:x+1}"; done ;;
    *)
      local shift=0
      if [ "$eyes" = right ]; then shift=1; fi
      for ((y = 5; y < 9; y++)); do
        for x in 4 5 10 11; do c=$((x + shift)); rows[y]="${rows[y]:0:c}w${rows[y]:c+1}"; done
      done ;;
  esac
  DL_DORA=()
  for ((y = 0; y < 7; y++)); do
    top="${rows[2 * y]}" bottom="${rows[2 * y + 1]}" line=''
    for ((x = 0; x < 16; x++)); do
      t="${top:x:1}" b="${bottom:x:1}"
      if [ "$t" = . ] && [ "$b" = . ]; then line="$line$DL_R "
      elif [ "$t" = . ]; then dl_esc 38 "$b"; line="$line$DL_R${DL_E}▄"
      elif [ "$b" = . ]; then dl_esc 38 "$t"; line="$line$DL_R${DL_E}▀"
      elif [ "$t" = "$b" ]; then dl_esc 38 "$t"; line="$line$DL_R${DL_E}█"
      else dl_esc 38 "$t"; fg="$DL_E"; dl_esc 48 "$b"; line="$line$DL_R$fg${DL_E}▀"
      fi
    done
    DL_DORA[y]="$line$DL_R"
  done
}

# DL_SEG and DL_FLASH: each letter of each row of the logo, in its colours and lit up white.
dl_letters() {
  local r k x start end ch line flash
  for ((r = 0; r < 6; r++)); do
    for ((k = 0; k < 7; k++)); do
      start="${DL_AT[k]}" end="${DL_AT[k + 1]}" line='' flash=''
      for ((x = start; x < end; x++)); do
        ch="${DL_ROWS[r]:x:1}"
        if [ "$DL_COLOR" = 1 ]; then
          if [ "$ch" = '#' ]; then dl_shade "$x"; else dl_esc 38 d; fi
          line="$line$DL_E"
        fi
        dl_glyph "$ch"
        line="$line$DL_E" flash="$flash$DL_E"
      done
      DL_SEG[r * 7 + k]="$line$DL_R"
      if [ "$DL_COLOR" = 1 ]; then dl_esc 38 w; flash="$DL_BOLD$DL_E$flash$DL_R"; fi
      DL_FLASH[r * 7 + k]="$flash"
    done
  done
}

# DL_TAG: her one-line introduction in a language (zh-hant, zh, en), cut where it is typed out. At
# most 57 columns, the logo's width: beside Dora it must never wrap (the animation redraws by lines).
dl_tagline() {
  local text
  case "$1" in
    zh-hant) text='你的 |AI |銷售|員工|：|找|客戶|、|寫|開發信|、|跟進|回覆|，|全天|不停|。' ;;
    zh) text='你的 |AI |销售|员工|：|找|客户|、|写|开发信|、|跟进|回复|，|全天|不停|。' ;;
    *) text='Your |AI |sales |employee: |finds |buyers, |writes, |follows |up.' ;;
  esac
  IFS='|' read -r -a DL_TAG <<< "$text"
}

# One line of the picture: Dora's row $1 and, beside it, $2 letters of the logo (the last one lit
# up when $3 is 1) or, on the last row, $4 pieces of the introduction.
dl_row() {
  local r="$1" letters="$2" flash="$3" typed="$4" k line="  "
  if [ "$DL_WIDTH" -ge 80 ]; then line="$line${DL_DORA[r]}   "; fi
  if [ "$r" -lt 6 ]; then
    for ((k = 0; k < letters; k++)); do
      if [ "$flash" = 1 ] && [ "$k" = $((letters - 1)) ]; then line="$line${DL_FLASH[r * 7 + k]}"
      else line="$line${DL_SEG[r * 7 + k]}"; fi
    done
  else
    line="$line$DL_SOFT"
    for ((k = 0; k < typed; k++)); do line="$line${DL_TAG[k]}"; done
    line="$line$DL_R"
  fi
  DL_LINE="$line"
}

dl_frame() {   # eyes letters flash typed; the cursor starts and ends below the picture
  local r
  printf '\033[7A'
  dl_dora "$1"
  for ((r = 0; r < 7; r++)); do dl_row "$r" "$2" "$3" "$4"; printf '\r%s\033[K\n' "$DL_LINE"; done
}

# Keys pressed while something draws are not echoed over it (read -s only hides them while it reads).
dl_hush() {
  DL_STTY=''
  if [ "$DL_TTY" = 1 ] && DL_STTY=$(stty -g < /dev/tty 2>/dev/null); then
    stty -echo < /dev/tty 2>/dev/null || DL_STTY=''
  fi
}
dl_unhush() {
  if [ -n "${DL_STTY:-}" ]; then stty "$DL_STTY" < /dev/tty 2>/dev/null || true; fi
  DL_STTY=''
}

# The logo, with her introduction in language $1: played once (animate) or just shown (still).
dl_logo() {
  local lang="$1" mode="${2:-still}" r k
  dl_tagline "$lang"
  if [ "$DL_TTY" != 1 ]; then
    printf 'Dealora · '; printf '%s' "${DL_TAG[@]}"; printf '\n'
    return 0
  fi
  if [ "$DL_WIDTH" -lt 60 ]; then
    printf '\n  %s%sDEALORA%s  ' "$DL_BOLD" "$DL_ACCENT" "$DL_R"; printf '%s' "${DL_TAG[@]}"; printf '\n\n'
    return 0
  fi
  dl_letters
  printf '\n'
  if [ "$mode" != animate ] || [ "$DL_ANIMATE" != 1 ]; then
    dl_dora open
    for ((r = 0; r < 7; r++)); do dl_row "$r" 7 0 "${#DL_TAG[@]}"; printf '%s\n' "$DL_LINE"; done
    printf '\n'
    return 0
  fi
  printf '\033[?25l'
  dl_hush
  trap 'dl_unhush; printf "\033[0m\033[?25h\n"; exit 130' INT
  printf '\n\n\n\n\n\n\n'
  dl_frame shut 0 0 0; sleep 0.35
  dl_frame open 0 0 0; sleep 0.2
  for ((k = 1; k <= 7; k++)); do dl_frame right "$k" 1 0; sleep 0.06; done
  dl_frame right 7 0 0; sleep 0.3
  dl_frame shut 7 0 0; sleep 0.1
  dl_frame open 7 0 0
  for ((k = 1; k <= ${#DL_TAG[@]}; k++)); do
    dl_row 6 7 0 "$k"; printf '\033[1A\r%s\033[K\n' "$DL_LINE"; sleep 0.03
  done
  trap - INT
  dl_unhush
  printf '\033[?25h\n'
}

# A heading: $1, with "$2/$3" after it when given.
dl_head() {
  if [ -n "${2:-}" ]; then
    printf '\n  %s%s◆ %s%s  %s%s/%s%s\n' "$DL_BOLD" "$DL_ACCENT" "$1" "$DL_R" "$DL_DIM" "$2" "$3" "$DL_R"
  else
    printf '\n  %s%s◆ %s%s\n' "$DL_BOLD" "$DL_ACCENT" "$1" "$DL_R"
  fi
}
dl_ok() { printf '  %s✓%s %s\n' "$DL_GREEN" "$DL_R" "$*"; }
dl_bad() { printf '  %s✗%s %s\n' "$DL_RED" "$DL_R" "$*" >&2; }
dl_warn() { printf '  %s!%s %s\n' "$DL_YELLOW" "$DL_R" "$*"; }
dl_note() { printf '  %s%s%s\n' "$DL_DIM" "$*" "$DL_R"; }

dl_clock() {   # m:ss since $1 (in $SECONDS)
  local s=$((SECONDS - $1))
  printf '%d:%02d' $((s / 60)) $((s % 60))
}

# dl_spin LABEL HINT [LOG]: one line that turns while the work after it runs (with HINT, such as
# how long it usually takes), until dl_done ends it as ✓ or ✗ with the time it took. The work runs
# in this shell, in the foreground: Ctrl+C reaches it, and so does set -e. With LOG, what the work
# writes to stderr goes there instead of breaking the line (its end is shown on a failure), and when
# the log mentions sudo (which asks for a password on the terminal itself), the line says so and
# keeps still until the log moves on, so the question stays readable. Without a terminal: the label.
DL_SPIN_PID='' DL_SPIN_LABEL='' DL_SPIN_START=0 DL_SPIN_LOG='' DL_SPIN_QUIET=0
dl_spin() {
  DL_SPIN_LABEL="$1" DL_SPIN_START="$SECONDS" DL_SPIN_LOG="${3:-}"
  if [ "$DL_TTY" != 1 ]; then printf '→ %s\n' "$1"; return 0; fi
  local hint="$2" log="${3:-}" main="$$"
  printf '\033[?25l'
  (
    i=0 size=-1 held=0
    spin=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠦' '⠧' '⠇' '⠏')
    while kill -0 "$main" 2>/dev/null; do          # it ends by itself if this script does
      if [ -n "$log" ]; then
        now="$({ wc -c < "$log"; } 2>/dev/null | tr -d ' ' || true)"
        if [ "$now" != "$size" ]; then
          size="$now" held=0
          last="$(tail -n 1 "$log" 2>/dev/null || true)"
          case "$last" in
            *sudo*) printf '\r\033[K  %s\n\033[?25h' "$last"; held=1 ;;
          esac
        fi
      fi
      if [ "$held" = 0 ]; then
        printf '\r  %s%s%s %s  %s%s  %s%s\033[K' "$DL_ACCENT" "${spin[i % 10]}" "$DL_R" "$DL_SPIN_LABEL" \
          "$DL_DIM" "$(dl_clock "$DL_SPIN_START")" "$hint" "$DL_R"
        i=$((i + 1))
      fi
      sleep 0.1
    done
  ) &
  DL_SPIN_PID=$!
  if [ -n "$log" ]; then
    mkdir -p "$(dirname "$log")"
    exec 9>&2 2>>"$log"
    DL_SPIN_QUIET=1
  fi
  trap 'dl_done 130; exit 130' INT TERM
  trap 'dl_done 1' EXIT
}

# dl_done STATUS [LOG [LABEL]]: the end of the line dl_spin began, saying LABEL instead when given
# (on success). On a failure the end of LOG (dl_spin's, unless given) is shown.
dl_done() {
  local status="$1" log="${2:-$DL_SPIN_LOG}"
  if [ -n "${3:-}" ] && [ "$status" = 0 ]; then DL_SPIN_LABEL="$3"; fi
  trap - INT TERM EXIT
  if [ "$DL_SPIN_QUIET" = 1 ]; then exec 2>&9 9>&-; DL_SPIN_QUIET=0; fi
  if [ -n "$DL_SPIN_PID" ]; then
    kill "$DL_SPIN_PID" 2>/dev/null || true
    wait "$DL_SPIN_PID" 2>/dev/null || true
    DL_SPIN_PID=''
    if [ "$status" = 0 ]; then
      printf '\r  %s✓%s %s  %s%s%s\033[K\n' "$DL_GREEN" "$DL_R" "$DL_SPIN_LABEL" "$DL_DIM" "$(dl_clock "$DL_SPIN_START")" "$DL_R"
    else
      printf '\r  %s✗%s %s\033[K\n' "$DL_RED" "$DL_R" "$DL_SPIN_LABEL"
    fi
    printf '\033[?25h'
  fi
  if [ "$status" != 0 ] && [ "$status" != 130 ] && [ -n "$log" ] && [ "$DL_TTY" = 1 ]; then
    tail -n 15 "$log" | sed 's/^/      /'
  fi
  return 0
}

# dl_task LABEL HINT LOG COMMAND...: COMMAND behind a dl_spin line, its output in LOG (without a
# terminal it shows as it comes: CI reads it). Returns the command's status. COMMAND is a program,
# or a function that checks its own steps: called like this, set -e does not stop a function.
dl_task() {
  local label="$1" hint="$2" log="$3" status=0
  shift 3
  mkdir -p "$(dirname "$log")" && : >> "$log"
  dl_spin "$label" "$hint" "$log"
  if [ "$DL_TTY" = 1 ]; then
    "$@" >> "$log" 2>&1 < /dev/null || status=$?
  else
    "$@" < /dev/null || status=$?
  fi
  dl_done "$status" "$log"
  return "$status"
}

# dl_menu QUESTION DEFAULT OPTION...: DL_PICK becomes the index of the option picked, with ↑ ↓
# and Enter, or its number. Asked on the terminal itself, so it also works with the script's own
# input taken (curl ... | bash). Without a terminal it is the default, unasked.
dl_menu() {
  local question="$1" n i key rest
  DL_PICK="$2"
  shift 2
  n=$#
  if [ "$DL_TTY" != 1 ] || ! { : < /dev/tty; } 2>/dev/null; then return 0; fi
  local options=("$@")
  printf '\n  %s%s%s\n' "$DL_BOLD" "$question" "$DL_R"
  printf '\033[?25l'
  dl_hush
  trap 'dl_unhush; printf "\033[?25h\n"; exit 130' INT
  while :; do
    for ((i = 0; i < n; i++)); do
      if [ "$i" = "$DL_PICK" ]; then
        printf '\r  %s%s› %s%s\033[K\n' "$DL_BOLD" "$DL_ACCENT" "${options[i]}" "$DL_R"
      else
        printf '\r    %s\033[K\n' "${options[i]}"
      fi
    done
    key=''
    IFS= read -rsn1 key < /dev/tty || { key=''; }
    case "$key" in
      $'\033')
        rest=''
        IFS= read -rsn2 rest < /dev/tty || true
        case "$rest" in
          '[A'|OA) DL_PICK=$(((DL_PICK + n - 1) % n)) ;;
          '[B'|OB) DL_PICK=$(((DL_PICK + 1) % n)) ;;
        esac ;;
      k) DL_PICK=$(((DL_PICK + n - 1) % n)) ;;
      j) DL_PICK=$(((DL_PICK + 1) % n)) ;;
      [1-9]) if [ "$key" -le "$n" ]; then DL_PICK=$((key - 1)); key=''; fi ;;
    esac
    printf '\033[%dA' "$n"
    if [ -z "$key" ]; then break; fi
  done
  for ((i = 0; i < n; i++)); do      # the answer stays, the rest fades
    if [ "$i" = "$DL_PICK" ]; then printf '\r  %s✓%s %s\033[K\n' "$DL_GREEN" "$DL_R" "${options[i]}"
    else printf '\r    %s%s%s\033[K\n' "$DL_DIM" "${options[i]}" "$DL_R"; fi
  done
  trap - INT
  dl_unhush
  printf '\033[?25h'
}
# <<< brand

dl_init

# The language: the one given (--set boss_language=...), else hers from an earlier setup, else
# asked, offering the computer's own first.
LANGUAGES=(zh zh-hant en)
guess_language() {
  local found
  found="$(printf '%s' "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" | tr '[:upper:]' '[:lower:]')"
  if [ -z "$found" ] || [ "${found%%[._]*}" = c ] || [ "${found%%[._]*}" = posix ]; then
    # A terminal without a locale of its own: the Mac's first language, as System Settings lists it.
    if [ "$(uname -s)" = Darwin ]; then
      found="$(defaults read -g AppleLanguages 2>/dev/null | sed -n 's/^ *"\{0,1\}\([A-Za-z-]*\).*/\1/p' | head -n 1 \
        | tr '[:upper:]' '[:lower:]' || true)"
    fi
  fi
  case "$found" in
    zh_tw*|zh_hk*|zh_mo*|zh-hant*|zh-tw*|zh-hk*|zh-mo*) echo zh-hant ;;
    zh*) echo zh ;;
    *) echo en ;;
  esac
}
SAVED="$DEALORA_HOME/hermes/profiles/dora/employee/company.json"
if [ -z "$LANG_CODE" ] && [ -f "$SAVED" ]; then
  LANG_CODE="$(sed -n 's/.*"boss_language": *"\([a-z-]*\)".*/\1/p' "$SAVED" | head -n 1)"
fi
case "$LANG_CODE" in zh|zh-hant|en) ;; *) LANG_CODE="" ;; esac
UPDATE=0
if [ -f "$SAVED" ]; then UPDATE=1; fi

dl_logo "${LANG_CODE:-$(guess_language)}" animate

if [ -z "$LANG_CODE" ]; then
  LANG_CODE="$(guess_language)"
  if [ "$ASK" = 1 ]; then
    default=0
    for i in 0 1 2; do if [ "${LANGUAGES[i]}" = "$LANG_CODE" ]; then default="$i"; fi; done
    dl_menu "选择语言 · 選擇語言 · Language" "$default" "简体中文" "繁體中文" "English"
    LANG_CODE="${LANGUAGES[DL_PICK]}"
  fi
fi

# The installer's own lines, in that language: t KEY [VALUE...] (the VALUEs fill its %s).
t() {
  local key="$1" text=""
  shift
  case "$LANG_CODE" in
    zh) case "$key" in
      plan) text='接下来在这台电脑上装好 Dora，你的 AI 销售员工：' ;;
      plan_get) text='下载 Dealora' ;;
      plan_runtime) text='安装她的运行环境 Hermes Agent（第一次要几分钟）' ;;
      plan_workbench) text='准备她的工作台' ;;
      plan_setup) text='设置：她用的模型、你的邮箱、你的公司、你的手机（大约 5 分钟）' ;;
      plan_start) text='她开工，工作台在浏览器里打开' ;;
      ready) text='先准备好两样东西：' ;;
      ready_key) text='她用的模型的 API key：DeepSeek、通义千问、OpenAI、Claude……哪一家都行' ;;
      ready_mail) text='一个她能用来写信的邮箱，和它给邮件程序用的密码（QQ 邮箱叫授权码，Gmail 叫应用专用密码）' ;;
      update) text='更新 Dealora：她的公司资料、设置和你改过的文件都会保留。' ;;
      log) text='详细记录：%s' ;;
      here) text='用这份代码：%s' ;;
      getting) text='下载 Dealora' ;;
      updating) text='更新 Dealora' ;;
      got) text='下载 Dealora %s' ;;
      updated) text='更新 Dealora 到 %s' ;;
      get_failed) text='拿不到 Dealora %s（%s）：检查一下网络，再运行一次安装。' ;;
      runtime_have) text='运行环境 Hermes Agent %s 已经装好' ;;
      runtime) text='安装运行环境 Hermes Agent %s' ;;
      runtime_hint) text='第一次要几分钟' ;;
      runtime_get_failed) text='下载不到运行环境的安装程序：检查一下和 GitHub 的连接，再运行一次安装。' ;;
      retrying) text='从 GitHub 下载没成功，%s 秒后再试一次。' ;;
      runtime_failed) text='运行环境没有装好。上面是它最后的几行，完整记录在 %s 和 %s。再运行一次安装就会重试。' ;;
      workbench) text='准备工作台' ;;
      workbench_failed) text='工作台没准备好：她照样能工作，之后用 %s 再拿。' ;;
      version_main) text='查不到最新发布版本，先从 main 安装。' ;;
      link_taken) text='%s 已经存在，而且不是 Dealora 的：请用 %s。' ;;
      setup) text='设置她' ;;
      start) text='开工' ;;
      clt) text='安装 Apple 的命令行工具' ;;
      clt_hint) text='这台 Mac 还没有 Apple 的命令行工具（git 在里面）：在弹出的窗口里点“安装”，装好后这里会自己接着来。' ;;
      clt_wait) text='通常 5 到 15 分钟' ;;
      clt_failed) text='命令行工具还没装好。装好以后（或者运行 xcode-select --install）再运行一次安装。' ;;
      clt_broken) text='git 用不了（%s）：运行 sudo xcodebuild -license accept，或者用 xcode-select --install 重装命令行工具，再运行一次安装。' ;;
      esac ;;
    zh-hant) case "$key" in
      plan) text='接下來在這台電腦上裝好 Dora，你的 AI 銷售員工：' ;;
      plan_get) text='下載 Dealora' ;;
      plan_runtime) text='安裝她的執行環境 Hermes Agent（第一次要幾分鐘）' ;;
      plan_workbench) text='準備她的工作台' ;;
      plan_setup) text='設定：她用的模型、你的郵箱、你的公司、你的手機（大約 5 分鐘）' ;;
      plan_start) text='她開工，工作台在瀏覽器裏打開' ;;
      ready) text='先準備好兩樣東西：' ;;
      ready_key) text='她用的模型的 API key：DeepSeek、通義千問、OpenAI、Claude……哪一家都行' ;;
      ready_mail) text='一個她能用來寫信的郵箱，和它給郵件程式用的密碼（Gmail 叫應用程式密碼）' ;;
      update) text='更新 Dealora：她的公司資料、設定和你改過的檔案都會保留。' ;;
      log) text='詳細記錄：%s' ;;
      here) text='用這份程式碼：%s' ;;
      getting) text='下載 Dealora' ;;
      updating) text='更新 Dealora' ;;
      got) text='下載 Dealora %s' ;;
      updated) text='更新 Dealora 到 %s' ;;
      get_failed) text='拿不到 Dealora %s（%s）：檢查一下網絡，再執行一次安裝。' ;;
      runtime_have) text='執行環境 Hermes Agent %s 已經裝好' ;;
      runtime) text='安裝執行環境 Hermes Agent %s' ;;
      runtime_hint) text='第一次要幾分鐘' ;;
      runtime_get_failed) text='下載不到執行環境的安裝程式：檢查一下和 GitHub 的連線，再執行一次安裝。' ;;
      retrying) text='從 GitHub 下載沒成功，%s 秒後再試一次。' ;;
      runtime_failed) text='執行環境沒有裝好。上面是它最後的幾行，完整記錄在 %s 和 %s。再執行一次安裝就會重試。' ;;
      workbench) text='準備工作台' ;;
      workbench_failed) text='工作台沒準備好：她照樣能工作，之後用 %s 再拿。' ;;
      version_main) text='查不到最新發佈版本，先從 main 安裝。' ;;
      link_taken) text='%s 已經存在，而且不是 Dealora 的：請用 %s。' ;;
      setup) text='設定她' ;;
      start) text='開工' ;;
      clt) text='安裝 Apple 的命令列工具' ;;
      clt_hint) text='這台 Mac 還沒有 Apple 的命令列工具（git 在裏面）：在跳出的視窗裏按「安裝」，裝好後這裏會自己接著來。' ;;
      clt_wait) text='通常 5 到 15 分鐘' ;;
      clt_failed) text='命令列工具還沒裝好。裝好以後（或者執行 xcode-select --install）再執行一次安裝。' ;;
      clt_broken) text='git 用不了（%s）：執行 sudo xcodebuild -license accept，或者用 xcode-select --install 重裝命令列工具，再執行一次安裝。' ;;
      esac ;;
  esac
  if [ -z "$text" ]; then
    case "$key" in
      plan) text='Next, Dora, your AI sales employee, gets set up on this computer:' ;;
      plan_get) text='Download Dealora' ;;
      plan_runtime) text='Install her runtime, Hermes Agent (a few minutes the first time)' ;;
      plan_workbench) text='Get her workbench ready' ;;
      plan_setup) text='Set up: her model, your mailbox, your company, your phone (about 5 minutes)' ;;
      plan_start) text='She starts, and her workbench opens in your browser' ;;
      ready) text='Have two things ready:' ;;
      ready_key) text='an API key for her model: DeepSeek, OpenAI, Claude, Gemini... any of them' ;;
      ready_mail) text='a mailbox she can write from, and its password for mail programs (Gmail calls it an app password)' ;;
      update) text='Updating Dealora: her company profile, her settings and every file you edited are kept.' ;;
      log) text='Details: %s' ;;
      here) text='Using this checkout: %s' ;;
      getting) text='Download Dealora' ;;
      updating) text='Update Dealora' ;;
      got) text='Download Dealora %s' ;;
      updated) text='Update Dealora to %s' ;;
      get_failed) text='Could not get Dealora %s from %s: check the connection and run the installer again.' ;;
      runtime_have) text='Runtime: Hermes Agent %s, already installed' ;;
      runtime) text='Install the runtime, Hermes Agent %s' ;;
      runtime_hint) text='a few minutes the first time' ;;
      runtime_get_failed) text='Could not download the runtime'"'"'s installer: check the connection to GitHub and run the installer again.' ;;
      retrying) text='The download from GitHub did not go through: trying again in %s seconds.' ;;
      runtime_failed) text='The runtime did not install. Its last lines are above; all of it is in %s and %s. Run the installer again to retry.' ;;
      workbench) text='Get the workbench ready' ;;
      workbench_failed) text='No workbench yet: she still works; get it later with %s.' ;;
      version_main) text='Could not find the latest release; installing from main.' ;;
      link_taken) text='%s exists and is not Dealora'"'"'s: use %s.' ;;
      setup) text='Setting her up' ;;
      start) text='Starting' ;;
      clt) text='Install Apple'"'"'s command line tools' ;;
      clt_hint) text='This Mac does not have Apple'"'"'s command line tools yet (git comes with them): click Install in the window that opened; this carries on by itself once they are in.' ;;
      clt_wait) text='usually 5 to 15 minutes' ;;
      clt_failed) text='The command line tools are not in place yet. Once they are (or run xcode-select --install), run the installer again.' ;;
      clt_broken) text='git does not work (%s): run sudo xcodebuild -license accept, or reinstall the command line tools with xcode-select --install, then run the installer again.' ;;
    esac
  fi
  # shellcheck disable=SC2059  # the text is the format: it holds the %s for the values
  printf "$text" "$@"
}

if [ "$UPDATE" = 1 ]; then
  printf '\n  %s\n' "$(t update)"
else
  printf '\n  %s%s%s\n' "$DL_BOLD" "$(t plan)" "$DL_R"
  n=1
  for step in get runtime workbench setup start; do
    printf '    %s%s%s  %s\n' "$DL_ACCENT" "$n" "$DL_R" "$(t "plan_$step")"
    n=$((n + 1))
  done
  printf '\n  %s\n' "$(t ready)"
  printf '    %s·%s %s\n' "$DL_ACCENT" "$DL_R" "$(t ready_key)"
  printf '    %s·%s %s\n' "$DL_ACCENT" "$DL_R" "$(t ready_mail)"
fi
dl_note "$(t log "$LOG")"
printf '\n'

# ------------------------------------------------------------------------- git, on a Mac
# A Mac without Apple's command line tools has only a stand-in for git, which offers to install them
# and fails. Ask macOS for them here, in her language, and wait while they install (the runtime's own
# installer needs them too).
need_git() {
  local waited=0 said
  [ "$(uname -s)" = Darwin ] || return 0
  git --version >/dev/null 2>&1 && return 0
  if xcode-select -p >/dev/null 2>&1; then          # installed, but git will not run (a license not accepted)
    said="$(git --version 2>&1 | head -n 1 || true)"
    die "$(t clt_broken "$said")"
  fi
  xcode-select --install >/dev/null 2>&1 || true
  dl_note "$(t clt_hint)"
  dl_spin "$(t clt)" "$(t clt_wait)"
  until xcode-select -p >/dev/null 2>&1 && git --version >/dev/null 2>&1; do
    sleep 5
    waited=$((waited + 5))
    if [ "$waited" -ge 3600 ]; then dl_done 1; die "$(t clt_failed)"; fi
  done
  dl_done 0
}
need_git

# ------------------------------------------------------------------------- Dealora itself
here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
RELEASE=""                                        # the release being installed, when it is one
resolve_latest_release() {
  local tag=""
  local final_url
  final_url="$(curl -fsSLI -o /dev/null -w '%{url_effective}' --max-time 15 "https://github.com/$GITHUB_REPO/releases/latest" 2>/dev/null || true)"
  tag="$(printf '%s\n' "$final_url" | sed -n 's|.*/releases/tag/\([^/?#]*\).*|\1|p' | head -n 1 || true)"
  if [ -z "$tag" ]; then
    tag="$(curl -fsSL --max-time 15 "https://api.github.com/repos/$GITHUB_REPO/releases/latest" 2>/dev/null \
      | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -n 1 || true)"
  fi
  printf '%s' "$tag"
}
get_dealora() {
  if [ -z "$VERSION" ]; then
    VERSION="$(resolve_latest_release)"
    VERSION="${VERSION:-main}"
  fi
  if [ ! -d "$REPO/.git" ]; then
    # A clone of a release's tag would print git's whole detached-HEAD notice; fetching does not.
    git init -q "$REPO" && git -C "$REPO" remote add origin "$DEALORA_REPO_URL" || return 1
  fi
  git -C "$REPO" fetch -q --depth 1 origin "$VERSION" && git -C "$REPO" checkout -q --detach FETCH_HEAD || return 1
  if [ -d "$REPO/.git" ] && [ "$fresh" = 0 ]; then DL_SPIN_LABEL="$(t updated "$VERSION")"; else DL_SPIN_LABEL="$(t got "$VERSION")"; fi
}
if [ -n "$here" ] && [ -f "$here/plugin/dealora/__init__.py" ] && [ -f "$here/bin/dealora" ]; then
  REPO="$here"                                    # run from a checkout: use it as it is
  dl_ok "$(t here "$REPO")"
else
  REPO="$DEALORA_HOME/dealora"
  fresh=1
  if [ -d "$REPO/.git" ]; then fresh=0; fi
  if [ -z "$VERSION" ]; then
    VERSION="$(resolve_latest_release)"
    if [ -z "$VERSION" ]; then
      VERSION="main"
      dl_warn "$(t version_main)"
    fi
  fi
  label="$(t getting)"
  if [ "$fresh" = 0 ]; then label="$(t updating)"; fi
  dl_task "$label" "" "$LOG" get_dealora || die "$(t get_failed "$VERSION" "$DEALORA_REPO_URL")"
  RELEASE="$VERSION"
fi

# ------------------------------------------------------------------------- the agent runtime
# fetch URL FILE. GitHub now and then turns a download away (429: too many requests from an address that
# many people share) or drops it: five tries, 5, 10, 20 and 40 seconds apart, each wait said.
fetch() {
  local delay=5
  until curl -fsSL --connect-timeout 20 "$1" -o "$2"; do
    [ "$delay" -le 40 ] || return 1
    dl_note "$(t retrying "$delay")"
    sleep "$delay"
    delay=$((delay * 2))
  done
}
ROOT="$DEALORA_HOME/hermes"
HERMES_SHA="$(awk 'NF { print $1; exit }' "$REPO/workbench/HERMES_REF")"
HERMES_VERSION="$(awk 'NF { print $NF; exit }' "$REPO/workbench/HERMES_REF")"
HERMES="$ROOT/hermes-agent/.hermes/bin/hermes"
installed="$([ -x "$HERMES" ] && (cd /tmp && HERMES_HOME="$ROOT" "$HERMES" --version 2>/dev/null) | grep -Eo 'v[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 || true)"
if [ "$installed" = "$HERMES_VERSION" ]; then
  dl_ok "$(t runtime_have "$installed")"
else
  installer="$(mktemp "${TMPDIR:-/tmp}/hermes-install.XXXXXX")"
  if [ -d "${HERMES_REPO_URL:-}" ]; then
    git -C "$HERMES_REPO_URL" show "$HERMES_SHA:scripts/install.sh" > "$installer"
  else
    fetch "https://raw.githubusercontent.com/NousResearch/hermes-agent/$HERMES_SHA/scripts/install.sh" "$installer" \
      || { rm -f "$installer"; die "$(t runtime_get_failed)"; }
  fi
  status=0
  HERMES_HOME="$ROOT" dl_task "$(t runtime "$HERMES_VERSION")" "$(t runtime_hint)" "$LOG" \
    bash "$installer" --hermes-home "$ROOT" --commit "$HERMES_SHA" --non-interactive --skip-browser --skip-computer-use \
    || status=$?
  rm -f "$installer"
  [ "$status" = 0 ] && [ -x "$HERMES" ] || die "$(t runtime_failed "$LOG" "$ROOT/logs/install.log")"
fi

# ------------------------------------------------------------------------- the workbench
# The release's prebuilt bundle, or a build from source (see workbench/scripts/get.sh).
GET_ARGS=()
if [ "$BUILD_WORKBENCH" = 1 ]; then GET_ARGS+=(--build); fi
DEALORA_VERSION="$RELEASE" HERMES_HOME="$ROOT" dl_task "$(t workbench)" "" "$LOG" \
  bash "$REPO/workbench/scripts/get.sh" ${GET_ARGS[@]+"${GET_ARGS[@]}"} \
  || dl_warn "$(t workbench_failed "$REPO/workbench/scripts/get.sh")"

# ------------------------------------------------------------------------- the dealora command
mkdir -p "$HOME/.local/bin"
link="$HOME/.local/bin/dealora"
if [ ! -e "$link" ] || [ -L "$link" ]; then
  ln -sfn "$REPO/bin/dealora" "$link"
else
  dl_warn "$(t link_taken "$link" "$REPO/bin/dealora")"
fi
printf 'HERMES_HOME=%s\nPROFILE=%s\n' "$ROOT" "dora" > "$DEALORA_HOME/dealora.env"
DEALORA="$REPO/bin/dealora"

# The workbench's port, the first time: the default, unless another Hermes installation here uses
# it or it is taken. Later runs keep what setup recorded.
busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
free_port() { local p="$1"; while busy "$p"; do p=$((p + 1)); done; echo "$p"; }
if [ ! -d "$ROOT/profiles/dora" ]; then
  if [ -d "$HOME/.hermes" ]; then
    export WEBAPP_PORT="${WEBAPP_PORT:-$(free_port 9130)}"
  else
    export WEBAPP_PORT="${WEBAPP_PORT:-$(free_port 9120)}"
  fi
fi

# ------------------------------------------------------------------------- her company
dl_head "$(t setup)"
export DEALORA_FROM_INSTALL=1
export DEALORA_LANGUAGE="$LANG_CODE"              # the lines speak it before setup has saved it
SETUP_ARGS+=(--set "boss_language=$LANG_CODE")
if [ "$ASK" = 1 ] && [ -t 0 ]; then
  "$DEALORA" setup ${SETUP_ARGS[@]+"${SETUP_ARGS[@]}"}
elif [ "$ASK" = 1 ] && [ -r /dev/tty ] && { : < /dev/tty; } 2>/dev/null; then
  "$DEALORA" setup ${SETUP_ARGS[@]+"${SETUP_ARGS[@]}"} < /dev/tty   # piped from curl: ask on the terminal
else
  "$DEALORA" setup --yes ${SETUP_ARGS[@]+"${SETUP_ARGS[@]}"}
fi

# What comes next, in the boss's language (the dealora command knows it once she is set up).
line() { "$DEALORA" line "$@" 2>/dev/null || printf '%s\n' "$1"; }
if "$DEALORA" is-running; then RUNNING=1; else RUNNING=0; fi
if ! "$DEALORA" model --check --offline >/dev/null 2>&1; then
  dl_warn "$(line install_no_model)"
elif [ "$START" = 1 ]; then
  dl_head "$(t start)"
  if [ "$RUNNING" = 1 ]; then
    "$DEALORA" restart                            # an update: the new version takes over
  else
    "$DEALORA" start
  fi
elif [ "$RUNNING" = 1 ]; then
  dl_warn "$(line install_old_version)"
else
  dl_note "$(line next_start)"
fi
line installed

#!/usr/bin/env bash
# install-cursor.sh - install the boomi-skills plugins in the Cursor desktop app, from this clone.
#
# Usage: ./install-cursor.sh [--no-hooks] [--uninstall] [--dir <directory>]
#
#   (no option)   every plugin of this repo is linked into Cursor's local plugin directory
#                 (~/.cursor/plugins/local/<plugin>). Reload Cursor afterwards. To update: git pull in this clone.
#   --no-hooks    the same, but boomi-conventions is installed without its hooks (no naming guard, no pull
#                 reminder, no session message): only its skills and scripts. Use it if a hook gets in your way.
#                 Run the script again without the option to put the hooks back.
#   --uninstall   remove what this script installed.
#   --dir <dir>   another plugin directory than ~/.cursor/plugins/local.
#
# It only creates and removes its own entries in that directory: a link into a clone of this repo, or the
# directory it made for --no-hooks. Anything else with the same name is left alone and reported.
# Works with the bash 3.2 of macOS. --no-hooks needs jq.

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.cursor/plugins/local"
MARKER=".installed-by-boomi-skills"
HOOKS_PLUGIN="boomi-conventions"
MODE="install"
HOOKS=true

die()  { echo "ERROR: $*" >&2; exit 1; }
warn() { echo "WARNING: $*" >&2; }
usage() { awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} {exit}' "${BASH_SOURCE[0]}"; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-hooks)  HOOKS=false; shift ;;
    --uninstall) MODE="uninstall"; shift ;;
    --dir)       [[ $# -ge 2 && -n "$2" ]] || die "--dir needs a value"; DEST="$2"; shift 2 ;;
    -h|--help)   usage; exit 0 ;;
    *)           die "Unknown option: $1 (see --help)" ;;
  esac
done

# Is $1 something this script put there? A link to plugins/<name> of a clone, or the --no-hooks directory.
is_ours() {
  local path="$1" name="$2"
  if [[ -L "$path" ]]; then
    [[ "$(readlink "$path")" == */plugins/"$name" ]]
  else
    [[ -d "$path" && -f "$path/$MARKER" ]]
  fi
}

# Remove an entry is_ours accepted. The --no-hooks directory is taken apart piece by piece (two links, a
# manifest, the marker) and never removed recursively: a file the user added there makes rmdir fail, and stays.
remove_ours() {
  local path="${1:?}"
  if [[ -L "$path" ]]; then
    rm -f -- "${path:?}"
    return 0
  fi
  local piece
  for piece in skills scripts .cursor-plugin/plugin.json "$MARKER"; do
    rm -f -- "${path:?}/${piece:?}"
  done
  rmdir -- "${path:?}/.cursor-plugin" "${path:?}" 2>/dev/null
}

install_without_hooks() {
  local src="$1" path="$2"
  command -v jq >/dev/null || die "--no-hooks needs jq"
  mkdir -p "$path/.cursor-plugin"
  : > "$path/$MARKER"
  jq 'del(.hooks)' "$src/.cursor-plugin/plugin.json" > "$path/.cursor-plugin/plugin.json"
  ln -s "$src/skills" "$path/skills"
  ln -s "$src/scripts" "$path/scripts"
}

FAILED=0
DONE=()
if [[ "$MODE" == "install" ]]; then mkdir -p "$DEST"; fi
for src in "$REPO"/plugins/*; do
  [[ -f "$src/.cursor-plugin/plugin.json" ]] || continue
  name="$(basename "$src")"
  path="$DEST/$name"
  if [[ -e "$path" || -L "$path" ]]; then
    if ! is_ours "$path" "$name"; then
      echo "ERROR: $path exists and was not installed by this script: left as it is. Move it away and run again." >&2
      FAILED=1
      continue
    fi
    if ! remove_ours "$path"; then
      echo "ERROR: $path holds files this script did not put there: they are left as they are. Move them away and run again." >&2
      FAILED=1
      continue
    fi
  elif [[ "$MODE" == "uninstall" ]]; then
    continue
  fi
  if [[ "$MODE" == "uninstall" ]]; then
    DONE+=("$name")
  elif ! $HOOKS && [[ "$name" == "$HOOKS_PLUGIN" ]]; then
    install_without_hooks "$src" "$path"
    DONE+=("$name (without hooks)")
  else
    ln -s "$src" "$path"
    DONE+=("$name")
  fi
done

if [[ "$MODE" == "uninstall" ]]; then
  echo "Removed from $DEST:"
else
  echo "Installed in $DEST:"
fi
for d in ${DONE[@]+"${DONE[@]}"}; do echo "  $d"; done
[[ ${#DONE[@]} -gt 0 ]] || echo "  nothing"
echo "Reload Cursor (or restart it)."
[[ "$MODE" == "install" ]] || exit "$FAILED"

for tool in python3 git jq; do
  command -v "$tool" >/dev/null || warn "$tool not found: the plugins need it."
done
# shellcheck source=plugins/boomi-conventions/scripts/companion-path.sh
source "$REPO/plugins/boomi-conventions/scripts/companion-path.sh"
if ! companion_scripts_dir "$PWD" >/dev/null; then
  warn "Boomi Companion not found. These plugins are an addition to it: clone its boomi-integration skill into"
  warn "~/.cursor/skills/boomi-integration (see the README), or set BOOMI_COMPANION_SCRIPTS."
fi
exit "$FAILED"

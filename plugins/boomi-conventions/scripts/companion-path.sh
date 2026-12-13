#!/usr/bin/env bash
# companion-path.sh - where the scripts of the Boomi Companion (skill boomi-integration) are. Sourced by
# boomi-mirror.sh and boomi-deployed.sh; it runs nothing by itself.
#
#   companion_scripts_dir <workspace>     prints the scripts directory, or prints nothing and returns 1
#   companion_search_places <workspace>   prints the places it looks in, one per line, in order
#
# Order, the first that is there wins:
#   1. BOOMI_COMPANION_SCRIPTS, used as it is;
#   2. Claude Code plugin: the newest bc-integration version in the plugin cache (the cache drops old versions on
#      update), under CLAUDE_CONFIG_DIR or ~/.claude;
#   3. the skill cloned as Boomi documents for Cursor, Codex, OpenCode and Claude Code without the plugin
#      (<skills dir>/boomi-integration), in the workspace first and then in the home directory.
# A cloned skill counts when its scripts/ has boomi-common.sh.
# Works with the bash 3.2 of macOS.

_companion_cache_glob() {
  printf '%s\n' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/cache/*/bc-integration/*/skills/boomi-integration/scripts"
}

_companion_standalone_places() {
  local ws="$1" base dir
  for base in "$ws" "$HOME"; do
    for dir in .cursor/skills .agents/skills .claude/skills .opencode/skills; do
      printf '%s\n' "$base/$dir/boomi-integration/scripts"
    done
  done
  printf '%s\n' "${XDG_CONFIG_HOME:-$HOME/.config}/opencode/skills/boomi-integration/scripts"
}

companion_search_places() {
  _companion_cache_glob
  _companion_standalone_places "${1:-$PWD}"
}

companion_scripts_dir() {
  local ws="${1:-$PWD}" found place
  if [[ -n "${BOOMI_COMPANION_SCRIPTS:-}" ]]; then
    printf '%s\n' "$BOOMI_COMPANION_SCRIPTS"
    return 0
  fi
  found=$(ls -d "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"/plugins/cache/*/bc-integration/*/skills/boomi-integration/scripts 2>/dev/null \
            | awk -F/ '{print $(NF-3) "\t" $0}' | sort -V | tail -1 | cut -f2- || true)
  if [[ -n "$found" ]]; then
    printf '%s\n' "$found"
    return 0
  fi
  while IFS= read -r place; do
    if [[ -f "$place/boomi-common.sh" ]]; then
      printf '%s\n' "$place"
      return 0
    fi
  done < <(_companion_standalone_places "$ws")
  return 1
}

companion_not_found_message() {
  printf 'Boomi Companion scripts not found. Looked in:\n'
  companion_search_places "${1:-$PWD}" | sed 's/^/  /'
  printf 'Install the Boomi Companion, or set BOOMI_COMPANION_SCRIPTS to the scripts directory of its boomi-integration skill.'
}

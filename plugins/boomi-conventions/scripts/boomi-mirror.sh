#!/usr/bin/env bash
# boomi-mirror.sh — READ-ONLY mirror of Boomi components into a local git repo.
#
# For each component it downloads EVERY remote version not yet mirrored
# (from the oldest to the newest) and creates ONE git commit per remote version:
#   - file:      local-copy/<type>/<componentId>.xml   (stable path: names change in Boomi)
#   - author:    the Boomi modifiedBy, with author date = Boomi modifiedDate
#   - committer: whoever runs the script, with commit date = download time
#   - trailers:  Boomi-Component-Id, Boomi-Version, Boomi-Name, Boomi-Type,
#                Boomi-Branch, Boomi-Modified-By, Boomi-Modified-Date, Pulled-For
#   - MANIFEST.tsv updated in the same commit (one row per component)
#
# Usage (run from the Boomi workspace: the directory with .env and active-development/;
# or pass --project <dir>):
#   bash boomi-mirror.sh --reason "TEXT" <componentId> [<componentId> ...]
#   bash boomi-mirror.sh --reason "TEXT" --folder "<id|name|%pattern%|path>"
#   bash boomi-mirror.sh --dry-run ...   # metadata only: shows what it would download
#   bash boomi-mirror.sh --reason "TEXT" --ids-file <file>   # one id per line ('#' comments ok)
#
# Sparse mode (--sparse): download ONLY the latest remote version plus the versions
# requested explicitly as <componentId>@<v>[,<v>...] (on the command line or in --ids-file),
# skipping the intermediate ones. Still one commit per version, in ascending order.
# A requested version older than the newest mirrored one and not mirrored yet is NOT
# committed (it would move the file backwards on HEAD): it is reported as a warning.
#
# Useful queries afterwards:
#   git -C local-copy log --format='%h %ad %an%n  %(trailers:key=Boomi-Version,valueonly,separator=)' -- process/<id>.xml
#   git -C local-copy log --grep='^Boomi-Version: 17$' -- process/<id>.xml   # commit for v17
#   git -C local-copy diff <commit-v13> <commit-v17> -- process/<id>.xml
#
# SAFETY — this script is read-only towards Boomi by construction:
#   * It never calls curl and never talks to the Boomi API directly. It only invokes
#     these three scripts of the Boomi Companion (bc-integration), all read-only:
#       boomi-version-history.sh  (POST ComponentMetadata/query, a query)
#       boomi-component-pull.sh   (GET Component/<id>~<version>)
#       boomi-component-search.sh (POST ComponentMetadata/query, only with --folder)
#     No push/create/deploy/undeploy/execute/extensions/branch script is ever called.
#   * Git: only local operations inside local-copy/ (init, add, commit).
#     No push, no fetch, no remote, no reset, no rewriting of history.
#   * Side effects of the skill scripts in active-development/ (one sync-state file per
#     pull, one inventory json per query) are removed afterwards, but only the exact
#     files this run created, after checking them.

set -euo pipefail

# Scripts of the Boomi Companion: see companion-path.sh for where they are looked for (set after --project is read).
# shellcheck source=companion-path.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/companion-path.sh"
SKILL_SCRIPTS=""
PROJECT_ROOT="$(pwd)"   # the Boomi workspace: the directory with .env and active-development/ (see --project)
REPO="${PROJECT_ROOT}/local-copy"
SLEEP_BETWEEN_PULLS="0.3"   # be polite with the API rate limit

# If it came from the shell, the pull script would inherit it and rewrite branchId in the XML.
unset BOOMI_DEFAULT_BRANCH_ID

die()  { echo "ERROR: $*" >&2; exit 1; }
info() { echo ">> $*"; }

usage() { awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} {exit}' "${BASH_SOURCE[0]}"; }

# --- Arguments ---
REASON=""
FOLDER=""
DRY_RUN=false
SPARSE=false
IDS_FILE=""
IDS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --reason)  [[ $# -ge 2 ]] || die "--reason needs a value"; REASON="$2"; shift 2 ;;
    --folder)  [[ $# -ge 2 ]] || die "--folder needs a value"; FOLDER="$2"; shift 2 ;;
    --project) [[ $# -ge 2 ]] || die "--project needs a value"; PROJECT_ROOT="$(cd "$2" && pwd)" || die "--project: not a directory: $2"; REPO="${PROJECT_ROOT}/local-copy"; shift 2 ;;
    --dry-run) DRY_RUN=true; shift ;;
    --sparse)  SPARSE=true; shift ;;
    --ids-file) [[ $# -ge 2 ]] || die "--ids-file needs a value"; IDS_FILE="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    -*)        die "Unknown option: $1" ;;
    *)         IDS+=("$1"); shift ;;
  esac
done
[[ -n "$REASON" ]] || die "--reason is required (it goes into the Pulled-For trailer)"
if [[ -n "$IDS_FILE" ]]; then
  [[ -f "$IDS_FILE" ]] || die "--ids-file not found: $IDS_FILE"
  while IFS= read -r line; do
    line="${line%%#*}"; line="${line//[[:space:]]/}"
    [[ -n "$line" ]] && IDS+=("$line")
  done < "$IDS_FILE"
fi
[[ -n "$FOLDER" || ${#IDS[@]} -gt 0 ]] || die "Give at least one componentId or --folder"
[[ -z "$FOLDER" || ${#IDS[@]} -eq 0 ]] || die "Use either componentIds or --folder, not both"
[[ "$REASON" != *$'\n'* ]] || die "--reason must be a single line"
is_uuid() { [[ "$1" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]; }
# Requested versions per component (sparse mode): one "<cid><TAB><v1,v2>" line per request, read by requested_versions.
# (Plain strings and read loops instead of associative arrays and mapfile: macOS has bash 3.2.)
REQ=""
requested_versions() { printf '%s' "$REQ" | awk -F'\t' -v id="$1" '$1 == id {printf "%s%s", sep, $2; sep = ","}'; }
PLAIN_IDS=()
for id in ${IDS[@]+"${IDS[@]}"}; do
  if [[ "$id" == *@* ]]; then
    $SPARSE || die "'$id': <componentId>@<versions> needs --sparse"
    vs="${id#*@}"; id="${id%%@*}"
    [[ "$vs" =~ ^[0-9]+(,[0-9]+)*$ ]] || die "Bad version list in '$id@$vs'"
    REQ+="${id}"$'\t'"${vs}"$'\n'
  fi
  is_uuid "$id" || die "Not a valid componentId: '$id'"
  PLAIN_IDS+=("$id")
done
IDS=()
while IFS= read -r id; do IDS+=("$id"); done < <(printf '%s\n' ${PLAIN_IDS[@]+"${PLAIN_IDS[@]}"} | awk 'NF && !seen[$0]++')

# --- Preconditions ---
cd "$PROJECT_ROOT"   # the skill scripts read ./.env and write to ./active-development
[[ -f .env ]] || die ".env not found in $PROJECT_ROOT: run from the Boomi workspace or pass --project <dir>"
SKILL_SCRIPTS="$(companion_scripts_dir "$PROJECT_ROOT")" || die "$(companion_not_found_message "$PROJECT_ROOT")"
for s in boomi-version-history.sh boomi-component-pull.sh boomi-component-search.sh; do
  [[ -f "${SKILL_SCRIPTS}/$s" ]] || die "Skill script not found: ${SKILL_SCRIPTS}/$s"
done
command -v jq  >/dev/null || die "jq is required"
command -v git >/dev/null || die "git is required"
# With BOOMI_DEFAULT_BRANCH_ID set, the pull rewrites branchId in the XML,
# so the copy would no longer be byte-for-byte what Boomi returned. Refuse.
# (Checks only that the variable has a value; it never prints it.)
if grep -Eq '^[[:space:]]*(export[[:space:]]+)?BOOMI_DEFAULT_BRANCH_ID=["'"'"']?[^"'"'"'[:space:]#]' .env; then
  die "BOOMI_DEFAULT_BRANCH_ID is set in .env: the pull would modify the XML (branchId). Remove it to run the mirror."
fi

# Removes ONE file only if it is inside the expected directory and matches the expected pattern.
remove_side_effect() {
  local f="$1" dir="$2" pattern="$3"
  [[ -n "$f" && -f "$f" ]] || return 0
  local abs; abs="$(cd "$(dirname "$f")" && pwd)/$(basename "$f")"
  [[ "$(dirname "$abs")" == "${PROJECT_ROOT}/${dir}" ]] || { echo "WARN: not removing $abs (unexpected directory)" >&2; return 0; }
  [[ "$(basename "$abs")" =~ $pattern ]]             || { echo "WARN: not removing $abs (unexpected name)" >&2; return 0; }
  rm -f -- "$abs"
}

# --- Local repo (created on first use; never touches other repos) ---
if [[ ! -d "$REPO/.git" ]]; then
  if $DRY_RUN; then
    info "(dry-run) local-copy/ does not exist yet: it would be created with git init"
  else
    [[ ! -e "$REPO" ]] || die "$REPO exists but is not a git repo: check it by hand"
    mkdir -p "$REPO"
    git -C "$REPO" init -q
    printf 'type\tcomponentId\tname\tversion\tbranch\tmodifiedDate\tmodifiedBy\tpath\n' > "$REPO/MANIFEST.tsv"
    git -C "$REPO" add -- MANIFEST.tsv
    git -C "$REPO" commit -q -m "Initialise the Boomi mirror (read-only)" -- MANIFEST.tsv
    info "Created git repo in $REPO"
  fi
fi
if [[ -d "$REPO/.git" ]]; then
  [[ "$(git -C "$REPO" rev-parse --show-toplevel)" == "$REPO" ]] || die "Unexpected repo root"
  [[ -z "$(git -C "$REPO" remote)" ]] || echo "WARN: local-copy has a remote configured; this script never pushes, but remember the XML contains encrypted credentials." >&2
fi

# --- Resolve componentIds from a folder (read-only) ---
if [[ -n "$FOLDER" ]]; then
  out=$(bash "${SKILL_SCRIPTS}/boomi-component-search.sh" --folder "$FOLDER" --recursive)
  echo "$out" | sed 's/^/   /'
  inv=$(echo "$out" | sed -n 's/^Found .* → \(active-development\/inventories\/component_search_[0-9_]*\.json\)$/\1/p' | tail -1)
  [[ -n "$inv" && -f "$inv" ]] || die "Could not find the component-search output"
  IDS=()
  while IFS= read -r id; do IDS+=("$id"); done < <(jq -r '.records[] | select(.deleted != true) | .componentId' "$inv" | sort -u)
  remove_side_effect "$inv" "active-development/inventories" '^component_search_[0-9_]+\.json$'
  [[ ${#IDS[@]} -gt 0 ]] || die "No components in folder '$FOLDER'"
  for id in ${IDS[@]+"${IDS[@]}"}; do
    is_uuid "$id" || die "Invalid componentId in the search result: '$id'"
  done
  info "${#IDS[@]} components to check"
fi

STAGE="$(mktemp -d)"
trap 'rm -rf -- "$STAGE"' EXIT

# Highest version already mirrored for a file (0 if none), read from the git trailers.
mirrored_max_version() {
  local rel="$1"
  [[ -d "$REPO/.git" ]] || { echo 0; return; }
  git -C "$REPO" log --format='%(trailers:key=Boomi-Version,valueonly,separator=)' -- "$rel" 2>/dev/null \
    | grep -E '^[0-9]+$' | sort -n | tail -1 | grep . || echo 0
}

# Replaces (or adds) the component's row in MANIFEST.tsv, keeping the header first and the rows sorted.
update_manifest() {
  local row="$1" cid="$2" m="$REPO/MANIFEST.tsv" tmp
  tmp="$(mktemp)"
  { head -1 "$m"; { tail -n +2 "$m" | awk -F'\t' -v id="$cid" '$2 != id'; printf '%s\n' "$row"; } | sort -t$'\t' -k1,1 -k3,3; } > "$tmp"
  mv -- "$tmp" "$m"
}

total_new=0
for cid in ${IDS[@]+"${IDS[@]}"}; do
  # 1) Version list (read-only metadata)
  out=$(bash "${SKILL_SCRIPTS}/boomi-version-history.sh" --component-id "$cid")
  hist=$(echo "$out" | sed -n 's/^Raw JSON: \(active-development\/inventories\/version_history_[0-9_]*\.json\)$/\1/p' | tail -1)
  [[ -n "$hist" && -f "$hist" ]] || die "Version history not found for $cid"
  versions_json=$(jq -c --arg cid "$cid" '[.result[] | select(.componentId == $cid)] | unique_by(.version) | sort_by(.version)' "$hist")
  remove_side_effect "$hist" "active-development/inventories" '^version_history_[0-9_]+\.json$'

  n=$(jq 'length' <<<"$versions_json")
  [[ "$n" -gt 0 ]] || { echo "WARN: no versions for $cid, skipping" >&2; continue; }
  ctype=$(jq -r '.[-1].type' <<<"$versions_json")
  [[ "$ctype" =~ ^[A-Za-z0-9._-]+$ ]] || die "Unexpected component type '$ctype' for $cid"
  rel="${ctype}/${cid}.xml"
  have=$(mirrored_max_version "$rel")
  if $SPARSE; then
    req_json=$(jq -cn --arg r "$(requested_versions "$cid")" '$r | split(",") | map(select(. != "") | tonumber)')
    # Requested versions not on the remote, or older than the mirror head and missing: warn only.
    for v in $(jq -r '.[]' <<<"$req_json"); do
      if ! jq -e --argjson v "$v" 'any(.[]; .version == $v)' <<<"$versions_json" >/dev/null; then
        echo "WARN: $cid v$v requested but not in the remote version history" >&2
      elif (( v <= have )) && [[ -z "$(git -C "$REPO" log -1 --format=%H --grep="^Boomi-Version: ${v}\$" -- "$rel")" ]]; then
        echo "WARN: $cid v$v requested, older than mirrored v$have and not mirrored: skipped" >&2
      fi
    done
    todo=$(jq -c --argjson have "$have" --argjson req "$req_json" \
      '(.[-1].version) as $latest | [.[] | select(.version > $have and (.version == $latest or (.version as $v | any($req[]; . == $v))))]' <<<"$versions_json")
  else
    todo=$(jq -c --argjson have "$have" '[.[] | select(.version > $have)]' <<<"$versions_json")
  fi
  ntodo=$(jq 'length' <<<"$todo")
  info "$cid ($(jq -r '.[-1].name' <<<"$versions_json")): remote v$(jq -r '.[-1].version' <<<"$versions_json"), mirrored v$have, to download: $ntodo$($SPARSE && [[ "$ntodo" -gt 0 ]] && echo " [$(jq -r 'map("v\(.version)") | join(",")' <<<"$todo")]")"
  if $DRY_RUN || [[ "$ntodo" -eq 0 ]]; then continue; fi

  mkdir -p "$REPO/$ctype"
  # 2) One pull + one commit per version, in ascending order
  while IFS= read -r meta; do
    ver=$(jq -r '.version' <<<"$meta")
    name=$(jq -r '.name' <<<"$meta")
    by=$(jq -r '.modifiedBy // empty' <<<"$meta"); [[ -n "$by" ]] || by="unknown@boomi"
    date=$(jq -r '.modifiedDate' <<<"$meta")
    branch=$(jq -r '.branchName // "main"' <<<"$meta")
    [[ "$ver" =~ ^[0-9]+$ ]] || die "Invalid version '$ver' for $cid"

    staged="$STAGE/mirror__${cid}__v${ver}.xml"
    bash "${SKILL_SCRIPTS}/boomi-component-pull.sh" --component-id "$cid" --version "$ver" --target-path "$staged" >/dev/null
    # The pull writes active-development/.sync-state/<basename>.json: remove it after checking it is ours.
    sync_file="active-development/.sync-state/mirror__${cid}__v${ver}.json"
    if [[ -f "$sync_file" ]] && [[ "$(jq -r '.file_path' "$sync_file")" == "$staged" ]]; then
      remove_side_effect "$sync_file" "active-development/.sync-state" '^mirror__[0-9a-f-]{36}__v[0-9]+\.json$'
    fi

    # Check that the file really is the requested component and version
    [[ -s "$staged" ]] || die "Empty file for $cid v$ver"
    root=$(grep -o -m1 '<bns:Component [^>]*>' "$staged" || true)
    root="${root%%$'\n'*}"
    [[ "$root" == *"componentId=\"$cid\""* ]] || die "componentId does not match in the pulled XML ($cid v$ver)"
    [[ "$root" == *" version=\"$ver\""* ]]     || die "version does not match in the pulled XML ($cid v$ver)"

    cp -- "$staged" "$REPO/$rel"
    # Boomi names may contain TAB/CR/LF (seen: a map whose name starts with a TAB): keep the TSV intact.
    name_tsv="${name//[$'\t\r\n']/ }"
    update_manifest "$(printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s' "$ctype" "$cid" "$name_tsv" "$ver" "$branch" "$date" "$by" "$rel")" "$cid"

    git -C "$REPO" add -- "$rel" MANIFEST.tsv
    GIT_AUTHOR_NAME="$by" GIT_AUTHOR_EMAIL="$by" GIT_AUTHOR_DATE="$date" \
      git -C "$REPO" commit -q --allow-empty \
        -m "${name} v${ver}" \
        -m "Boomi-Component-Id: ${cid}
Boomi-Version: ${ver}
Boomi-Name: ${name}
Boomi-Type: ${ctype}
Boomi-Branch: ${branch}
Boomi-Modified-By: ${by}
Boomi-Modified-Date: ${date}
Pulled-For: ${REASON}" \
        -- "$rel" MANIFEST.tsv
    total_new=$((total_new + 1))
    sleep "$SLEEP_BETWEEN_PULLS"
  done < <(jq -c '.[]' <<<"$todo")
done

if $DRY_RUN; then
  info "Dry-run finished: no files downloaded, no commits."
else
  info "Done: $total_new new versions mirrored in $REPO"
fi

#!/usr/bin/env bash
# boomi-deployed.sh — READ-ONLY inventory of what is deployed on the Boomi account.
#
# Writes into <out-dir>:
#   environments.json            Environment/query result (all environments)
#   deployed_packages.json       DeployedPackage/query result (active=true only)
#   manifests/<packageId>.json   PackagedComponentManifest of each deployed package
#   deployed.tsv                 one row per (deployment, packaged component):
#     envName envId deploymentId packageId packageVersion rootId rootType rootVersion
#     deployedDate deployedBy componentId componentVersion
#   (the manifest API returns no names/types: boomi-tag-snapshots.py adds them from MANIFEST.tsv)
#
# Usage (run from the Boomi workspace: the directory with .env; or pass --project <dir>):
#   bash boomi-deployed.sh --out <dir>
#
# SAFETY — read-only by construction. The only API calls are:
#   POST Environment/query                (query)
#   POST DeployedPackage/query[/queryMore] (query)
#   GET  PackagedComponentManifest/<packageId>
# api_read() refuses any other method/endpoint. No deploy, undeploy, package
# creation or any other write is possible through this script.

set -euo pipefail

# Scripts of the Boomi Companion: BOOMI_COMPANION_SCRIPTS if set, else the latest installed bc-integration
# version (the plugin cache drops old versions on update).
SKILL_DIR="${BOOMI_COMPANION_SCRIPTS:-$(ls -d "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"/plugins/cache/*/bc-integration/*/skills/boomi-integration/scripts 2>/dev/null | awk -F/ '{print $(NF-3) "\t" $0}' | sort -V | tail -1 | cut -f2- || true)}"
PROJECT_ROOT="$(pwd)"   # the Boomi workspace: the directory with .env and active-development/ (see --project)

die() { echo "ERROR: $*" >&2; exit 1; }

OUT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out) [[ $# -ge 2 ]] || die "--out needs a value"; OUT="$2"; shift 2 ;;
    --project) [[ $# -ge 2 ]] || die "--project needs a value"; PROJECT_ROOT="$(cd "$2" && pwd)" || die "--project: not a directory: $2"; shift 2 ;;
    -h|--help) awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} {exit}' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done
[[ -n "$OUT" ]] || die "--out is required"
mkdir -p "$OUT/manifests"
OUT="$(cd "$OUT" && pwd)"

cd "$PROJECT_ROOT"
[[ -f .env ]] || die ".env not found in $PROJECT_ROOT: run from the Boomi workspace or pass --project <dir>"
[[ -n "$SKILL_DIR" && -f "${SKILL_DIR}/boomi-common.sh" ]] || die "Boomi Companion (bc-integration) boomi-common.sh not found: install the plugin or set BOOMI_COMPANION_SCRIPTS"
# shellcheck source=/dev/null
source "${SKILL_DIR}/boomi-common.sh"
load_env
require_env BOOMI_API_URL BOOMI_USERNAME BOOMI_API_TOKEN BOOMI_ACCOUNT_ID
require_tools curl jq

# Read-only gate: every call goes through here.
api_read() {
  local method="$1" endpoint="$2"; shift 2
  case "${method} ${endpoint}" in
    "POST Environment/query"|"POST DeployedPackage/query"|"POST DeployedPackage/queryMore") ;;
    "GET PackagedComponentManifest/"*)
      [[ "${endpoint#PackagedComponentManifest/}" =~ ^[0-9a-f-]{36}$ ]] || die "Bad packageId in $endpoint" ;;
    *) die "Refusing non read-only call: ${method} ${endpoint}" ;;
  esac
  boomi_api -X "$method" "$(build_api_url "$endpoint" false)" -H "Accept: application/json" "$@"
}

# 1) Environments
api_read POST Environment/query -H "Content-Type: application/json" -d '{"QueryFilter":{}}'
[[ "$RESPONSE_CODE" == "200" ]] || die "Environment/query failed (HTTP $RESPONSE_CODE)"
echo "$RESPONSE_BODY" | jq '.' > "$OUT/environments.json"
echo ">> Environments:"; jq -r '.result[] | "   \(.name)\t\(.classification // "")\t\(.id)"' "$OUT/environments.json"

# 2) Active deployed packages (query + queryMore, same loop as paginate_query but gated)
pages="$(mktemp)"; trap 'rm -f -- "$pages"' EXIT
body='{"QueryFilter":{"expression":{"property":"active","operator":"EQUALS","argument":["true"]}}}'
api_read POST DeployedPackage/query -H "Content-Type: application/json" -d "$body"
[[ "$RESPONSE_CODE" == "200" ]] || die "DeployedPackage/query failed (HTTP $RESPONSE_CODE): $RESPONSE_BODY"
echo "$RESPONSE_BODY" | jq -c '.result // []' >> "$pages"
token=$(echo "$RESPONSE_BODY" | jq -r '.queryToken // empty')
while [[ -n "$token" ]]; do
  api_read POST DeployedPackage/queryMore -H "Content-Type: text/plain" -d "$token"
  [[ "$RESPONSE_CODE" == "200" ]] || die "DeployedPackage/queryMore failed (HTTP $RESPONSE_CODE)"
  echo "$RESPONSE_BODY" | jq -c '.result // []' >> "$pages"
  token=$(echo "$RESPONSE_BODY" | jq -r '.queryToken // empty')
done
jq -s 'add // []' "$pages" > "$OUT/deployed_packages.json"
echo ">> Active deployments: $(jq 'length' "$OUT/deployed_packages.json")"

# 3) Manifest of each deployed package
mapfile -t PKGS < <(jq -r '.[].packageId' "$OUT/deployed_packages.json" | sort -u)
for p in "${PKGS[@]}"; do
  f="$OUT/manifests/$p.json"
  [[ -s "$f" ]] && continue
  api_read GET "PackagedComponentManifest/$p"
  [[ "$RESPONSE_CODE" == "200" ]] || die "PackagedComponentManifest/$p failed (HTTP $RESPONSE_CODE)"
  echo "$RESPONSE_BODY" | jq '.' > "$f"
  sleep 0.2
done
echo ">> Manifests: ${#PKGS[@]}"

# 4) Flat TSV
{
  printf 'envName\tenvId\tdeploymentId\tpackageId\tpackageVersion\trootId\trootType\trootVersion\tdeployedDate\tdeployedBy\tcomponentId\tcomponentVersion\n'
  jq -c '.[]' "$OUT/deployed_packages.json" | while IFS= read -r d; do
    pkg=$(jq -r '.packageId' <<<"$d")
    env=$(jq -r '.environmentId' <<<"$d")
    envname=$(jq -r --arg e "$env" '.result[] | select(.id == $e) | .name' "$OUT/environments.json")
    jq -r --arg en "$envname" --argjson d "$d" '
      .componentInfo[] | [
        $en, $d.environmentId, $d.deploymentId, $d.packageId, ($d.packageVersion // ""),
        $d.componentId, ($d.componentType // ""), ($d.componentVersion|tostring),
        ($d.deployedDate // ""), ($d.deployedBy // ""),
        .id, (.version|tostring)
      ] | @tsv' "$OUT/manifests/$pkg.json"
  done
} > "$OUT/deployed.tsv"
echo ">> Wrote $OUT/deployed.tsv ($(($(wc -l < "$OUT/deployed.tsv") - 1)) rows)"

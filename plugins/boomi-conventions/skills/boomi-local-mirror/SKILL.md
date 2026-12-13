---
name: boomi-local-mirror
description: Use when downloading or reading Boomi components in a workspace whose pull mode is the local mirror (a local-copy/ git repo), when a component's Boomi versions must be compared or an old version found, when asked what is deployed in an environment, or when a dated snapshot of the platform or of the deployed components is needed.
---

# Boomi local mirror

## Overview

**Everything downloaded from Boomi is kept and versioned locally.** Components go into `local-copy/`, a git repo
inside the workspace, with one commit per Boomi version. The Companion's `active-development/` stays what it is: a
disposable working area for building and pushing.

This mode replaces the Companion's plain pull only for the user who chose it (`pull_mode: mirror`, see
`boomi-workflow-setup`). If the session context does not say that mirror mode is active, check with
`boomi-workflow-mode.py show` before using it; if it is not chosen yet, ask first.

The scripts are in the plugin's `scripts/` directory, two levels above this skill's base directory
(`<base>/../../scripts/`); where the tool has session hooks (Claude Code, Cursor) the
session-start context prints the absolute path. Run them from the workspace
directory (the one with `.env`), or pass `--project <dir>`. They need the Boomi Companion installed, `jq` and `git`.

## Quick reference

```bash
# download: every version not mirrored yet, one commit each
bash <scripts>/boomi-mirror.sh --reason "<ticket or purpose>" <componentId> [<componentId> ...]
bash <scripts>/boomi-mirror.sh --reason "..." --folder "<id|name|%pattern%|path>"
bash <scripts>/boomi-mirror.sh --reason "..." --ids-file ids.txt
# only the latest version, plus the ones asked for
bash <scripts>/boomi-mirror.sh --sparse --reason "..." <componentId> <componentId>@12,15
# what it would download, without downloading
bash <scripts>/boomi-mirror.sh --dry-run --reason "..." --folder "..."
```

| In `local-copy/` | |
|---|---|
| `<type>/<componentId>.xml` | The component. The path never changes when the component is renamed in Boomi |
| `MANIFEST.tsv` | One row per component: type, id, name, version, branch, modified date and user, path |
| Commit author and date | The Boomi `modifiedBy` and `modifiedDate` of that version |
| Commit trailers | `Boomi-Component-Id`, `Boomi-Version`, `Boomi-Name`, `Boomi-Type`, `Boomi-Branch`, `Boomi-Modified-By`, `Boomi-Modified-Date`, `Pulled-For` (the `--reason`) |

## Downloading

- `--reason` is required and goes into the history: a ticket, or what the analysis is for.
- One API call per version. Before mirroring a folder, or a component with a long history, for the first time,
  run `--dry-run` and tell the user how many versions it will download. Offer `--sparse` when they only need the
  current state.
- Find a component by name with `grep` on `MANIFEST.tsv`, then read `local-copy/<path>`.
- The mirror refuses to run when `.env` sets `BOOMI_DEFAULT_BRANCH_ID` (the pull would rewrite `branchId`, and
  the copy would no longer be what Boomi returned).

## Versions

```bash
# history of a component
git -C local-copy log --format='%h %ad %an  v%(trailers:key=Boomi-Version,valueonly,separator=)' --date=short -- process/<id>.xml
# the commit of version 17, then a diff between two versions
git -C local-copy log -1 --format=%h --grep='^Boomi-Version: 17$' -- process/<id>.xml
git -C local-copy diff <commit-v13> <commit-v17> -- process/<id>.xml
# a version's file without moving HEAD
git -C local-copy show <commit>:process/<id>.xml
```

With `--sparse` the intermediate versions are not there: a version older than the newest mirrored one cannot be
added later (it would move the file backwards). Say so when the user asks for one.

## Building and pushing

Create, push and deploy stay the Companion's, through `active-development/`:

1. Mirror the component (the state before the change is in the history).
2. Pull it into `active-development/` with the Companion, modify, push.
3. Mirror it again: the pushed version becomes a commit.

A plain `boomi-component-pull.sh` for step 2 is expected; the plugin's hook only reminds you of steps 1 and 3.
To read or analyse a component, use the mirror and never the plain pull.

## Snapshots

Two kinds of annotated tags, created by `boomi-tag-snapshots.py` (local only, it never talks to Boomi):

| Tag | Holds |
|---|---|
| `platform/<date>` | `main` HEAD, after checking that every in-scope component is mirrored at its current version |
| `deployed/<ENV>/<date>` | A commit off `main` with exactly the versions deployed in that environment, `DEPLOYED.tsv` and the raw `deployed_packages.json`; a component deployed in several versions has the highest in `<type>/` and the others in `_other-versions/` |

```bash
OUT=<a directory outside local-copy>
# 1. what is deployed (read-only: Environment/query, DeployedPackage/query, PackagedComponentManifest)
bash <scripts>/boomi-deployed.sh --out "$OUT"
# 2. scope: componentId<TAB>currentVersion of the in-scope components, from a Companion component search
jq -r '.records[] | select(.deleted != true) | [.componentId, .version] | @tsv' \
   active-development/inventories/component_search_<timestamp>.json > "$OUT/scope.tsv"
# 3. mirror the current versions and the deployed ones
{ cut -f1 "$OUT/scope.tsv"
  tail -n +2 "$OUT/deployed.tsv" | cut -f11,12 | sort -u \
    | awk -F'\t' '{v[$1] = v[$1] (v[$1] ? "," : "") $2} END {for (c in v) print c "@" v[c]}'; } > "$OUT/ids.txt"
bash <scripts>/boomi-mirror.sh --sparse --reason "snapshot <date>" --ids-file "$OUT/ids.txt"
# 4. tags: --dry-run first, show the result to the user, then for real
python3 -I <scripts>/boomi-tag-snapshots.py --deployed-dir "$OUT" --scope "$OUT/scope.tsv" --date <YYYY-MM-DD> \
   --scope-note "<which folders are in scope, which are left out>" --dry-run
```

Agree the scope with the user before step 2 (which folders, which are left out) and put it in `--scope-note`. The
tag script stops and lists what is missing when the mirror is behind: mirror those versions and run it again.

`boomi-deployed.sh` alone answers "what is deployed where": `deployed.tsv` has one row per environment, deployment
and packaged component, with versions.

## Safety

- The three scripts are read-only towards Boomi: the mirror runs only the Companion's version-history, pull and
  search scripts; `boomi-deployed.sh` refuses any call that is not one of its three reads.
- `local-copy/` is local. The XML holds encrypted credentials: adding a remote or pushing the repo is the user's
  decision, never yours.
- Never rewrite the mirror's history (no reset, rebase, amend) and never commit to it by hand: every commit is a
  Boomi version, every tag a dated statement.

## Common mistakes

| Mistake | Fix |
|---|---|
| Reading a component with a plain pull because it is quicker | Mirror it: what was analysed must be in `local-copy/` |
| Mirroring a whole folder without `--dry-run` | Count first, tell the user, offer `--sparse` |
| Reading `active-development/` to know the current version | It may be old: mirror, then read `local-copy/` |
| Forgetting to mirror after a push | The mirror ends one version behind the platform |
| Editing files in `local-copy/` | Edit in `active-development/`; `local-copy/` only receives what Boomi returned |
| A vague `--reason` ("update") | The ticket or the purpose: it is what the history is read by later |

---
name: boomi-workflow-setup
description: Use when the session context says a Boomi working mode is not chosen yet, when the user asks which naming conventions or which way of downloading components is active, or wants to change one (house PP_/D_ names or Companion DPP_/DDP_, local git mirror or plain pull) for this project or for all their projects.
---

# Boomi workflow setup

## Overview

The `boomi-conventions` plugin works differently from the Boomi Companion (skill `boomi-integration`; `bc-integration:boomi-integration` in Claude Code) in
two ways. Neither is applied until the user has been told the difference and has chosen. The choice is recorded,
so the question is asked once.

| Setting | Modes | Enforcement |
|---|---|---|
| `naming` | `house` or `companion` | `house`: a hook refuses new `DPP_`/`DDP_` names and unprefixed subprocesses |
| `pull_mode` | `mirror` or `companion` | `mirror`: a hook reminds, never refuses |

The two settings are independent: any combination is valid.

## What to tell the user

Say this in the user's language, short, before asking. Both columns are legitimate choices: do not push one.

**Naming**

| | `house` | `companion` (Boomi default) |
|---|---|---|
| Dynamic Process Property | `PP_BATCH_ID` | `DPP_BATCH_ID` |
| Dynamic Document Property | `D_SEGMENT` | `DDP_SEGMENT` |
| Subprocess / unit test process | `[S] Name` / `[UT] Name - scenario` | no rule |
| Consequence | Names differ from Boomi's documentation, the Companion examples and what other Boomi developers expect; shorter names, scope and role visible at a glance. Existing names are never renamed on their own | Same names as everyone who uses the Companion; no prefix rules for processes |

**Downloading components**

| | `mirror` | `companion` (Boomi default) |
|---|---|---|
| Where files go | `local-copy/`, a local git repo | `active-development/`, disposable working files |
| History | One commit per Boomi version, with the Boomi author and date; tags for "what is on the platform" and "what is deployed" on a date | Only the version pulled last |
| Cost | One API call per version downloaded; a repo that grows and that holds the XML (with encrypted credentials) on this machine | None |
| Building and pushing | Unchanged: still through `active-development/`, then the component is mirrored again | Unchanged |

## What to ask

For each setting that is not chosen yet, ask two things (with the question tool when there is one, both settings
in the same round):

1. **Mode**: house or companion; mirror or companion.
2. **Scope**: this project or customer only, or all the user's projects.

Evidence in the workspace is a hint to mention, not an answer: a `local-copy/` git repo, components that already
use `PP_` or `DPP_`, project instructions (`CLAUDE.md`, `AGENTS.md`, Cursor rules) that state conventions. The user decides.

Choose the scope with them like this: a rule the customer or the team imposes is a **project** choice (the file can
be committed, so everyone who works on the project gets it); the user's own way of working is a **user** choice. A
project choice always wins over the user's, in both directions.

## Recording the answer

The script is in the plugin's `scripts/` directory, two levels above this skill's base directory
(`<base>/../../scripts/`); where the tool has session hooks (Claude Code, Cursor) the
session-start context prints its absolute path. Run it from the workspace directory.

```bash
python3 <scripts>/boomi-workflow-mode.py show
python3 <scripts>/boomi-workflow-mode.py set naming house --scope user --explained
python3 <scripts>/boomi-workflow-mode.py set pull_mode mirror --scope project --explained
python3 <scripts>/boomi-workflow-mode.py unset pull_mode --scope project     # back to the user level, or to "ask"
```

- `--explained` states that you explained the difference and the user chose. Pass it only when both are true:
  the script refuses without it.
- `--scope project` writes `.boomi-workflow` in the workspace; `--scope user` writes
  `~/.config/boomi-skills/workflow.json`. Never edit these files by hand.
- After recording, tell the user in one line what is active and at which level.

The choice applies at once: the naming guard reads it at every call, and you follow the chosen mode for the rest of
the session (the session-start message is refreshed at the next session). With `house` load
`boomi-coding-conventions`; with `mirror` load `boomi-local-mirror`.

## When there is nobody to ask

If the user cannot answer (a subagent, a non-interactive run), record nothing and work with the Boomi Companion
defaults: nothing is enforced while a setting is not chosen. Say in your final answer that the choice is still open.

## Common mistakes

| Mistake | Fix |
|---|---|
| Recording a mode because the workspace "obviously" uses it | Ask: the record says the user was told the difference |
| Asking again when a setting is already chosen | `show` first; ask only for what is "not chosen yet", or when the user wants a change |
| Asking only the mode | The scope is the second half of the choice |
| Treating the two settings as one | House naming with plain pull, or mirror with Companion naming, are valid |
| Choosing `--scope user` for a rule that belongs to one customer | Project scope, so it does not follow the user to other customers |

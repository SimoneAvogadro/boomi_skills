#!/usr/bin/env python3
"""SessionStart hook: in a Boomi workspace, state the working mode the user chose (see workflow_settings.py).

A directory is a Boomi workspace when it has active-development/ (Boomi Companion layout) or a
.env that defines BOOMI_ variables. Elsewhere the hook prints nothing.

For each of the two settings (naming, pull_mode):
  chosen, non-Companion mode  the rule is stated, with the level it comes from
  chosen, Companion mode      nothing is said: the Boomi Companion applies as it is
  not chosen yet              the agent is told to explain the difference and ask (skill boomi-workflow-setup)
"""
import json
import os
import sys

from workflow_settings import resolve

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIRROR_SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "boomi-mirror.sh")
MODE_SCRIPT = os.path.join(PLUGIN_ROOT, "scripts", "boomi-workflow-mode.py")

NAMING = (
    "The Boomi naming conventions of the boomi-conventions plugin (skill "
    "boomi-conventions:boomi-coding-conventions) take precedence over the naming used in the "
    "bc-integration:boomi-integration references and examples: "
    "PP_ for dynamic process properties (not DPP_), D_ for dynamic document properties (not DDP_), "
    "'[S] ' prefix for subprocesses, '[UT] ' prefix for unit test processes. Load that skill before "
    "creating or renaming Boomi components. A project or customer skill (or the workspace CLAUDE.md) with "
    "its own conventions wins over these."
)
MIRROR = (
    "Local mirror mode (skill boomi-conventions:boomi-local-mirror): download Boomi components with "
    f"`bash {MIRROR_SCRIPT} --reason \"<why>\" <componentId>...`, which keeps every downloaded version in the "
    "git repo local-copy/ (one commit per Boomi version). A plain boomi-component-pull.sh into "
    "active-development/ is discouraged: use it only for a file you are about to modify and push, and mirror "
    "that component too. Load the skill before downloading, comparing versions or taking a snapshot."
)
ASK = (
    "Boomi working mode not chosen yet for: {missing}. Before the first operation on Boomi components in this "
    "session (creating, renaming, downloading), load the skill boomi-conventions:boomi-workflow-setup, explain "
    "to the user how each mode differs from the Boomi Companion default and ask which mode they want and "
    "whether the choice applies to this project only or to all their projects; record the answer with "
    f"`python3 {MODE_SCRIPT}`. Until the user answers, the Boomi Companion defaults apply (no naming guard, "
    "plain pull) and nothing is enforced."
)
SCOPE_NOTE = {"project": "chosen for this project (.boomi-workflow)",
              "user": "the user's default for all projects"}


def is_boomi_workspace(cwd):
    if os.path.isdir(os.path.join(cwd, "active-development")):
        return True
    try:
        with open(os.path.join(cwd, ".env"), encoding="utf-8") as f:
            return any(line.lstrip().startswith("BOOMI_") for line in f)
    except (OSError, UnicodeDecodeError):
        return False


def context(cwd):
    parts, missing = [], []
    naming, naming_scope = resolve(cwd, "naming")
    if naming == "house":
        parts.append(f"{NAMING} ({SCOPE_NOTE[naming_scope]}.)")
    elif naming is None:
        missing.append("naming conventions (house PP_/D_/[S]/[UT], or the Companion's DPP_/DDP_)")
    pull, pull_scope = resolve(cwd, "pull_mode")
    if pull == "mirror":
        note = SCOPE_NOTE[pull_scope]
        if pull_scope == "user" and not os.path.isdir(os.path.join(cwd, "local-copy", ".git")):
            note += "; this workspace has no local-copy/ yet, the first download creates it"
        parts.append(f"{MIRROR} ({note}.)")
    elif pull is None:
        missing.append("how components are downloaded (local git mirror, or the Companion's plain pull)")
    if missing:
        parts.append(ASK.format(missing="; ".join(missing)))
    return "\n\n".join(parts)


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    cwd = data.get("cwd") or os.getcwd()
    if is_boomi_workspace(cwd):
        text = context(cwd)
        if text:
            json.dump({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                              "additionalContext": text}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())

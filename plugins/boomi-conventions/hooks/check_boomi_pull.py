#!/usr/bin/env python3
"""PreToolUse advice for the local mirror mode of the boomi-conventions plugin.

Runs only in a Boomi workspace where pull_mode is "mirror" (see workflow_settings.py). When a Bash call runs
the Companion's boomi-component-pull.sh directly, it adds a reminder to the agent's context. It NEVER denies
the call: in mirror mode a plain pull is discouraged, not forbidden (a file about to be modified and pushed
is pulled into active-development/ as the Companion expects).

Reads the hook JSON from stdin; prints the advice as JSON on stdout, nothing otherwise. With --cursor it reads
and answers in Cursor's hook format (see hook_io.py); there it is wired to postToolUse, because Cursor documents
no way to add context to an allowed command before it runs, so the reminder arrives after the pull.
"""
import sys

import hook_io
from session_context import MIRROR_SCRIPT, is_boomi_workspace
from workflow_settings import resolve

PULL_SCRIPT = "boomi-component-pull.sh"
ADVICE = (
    "Local mirror mode is active in this workspace (skill boomi-conventions:boomi-local-mirror): a plain "
    f"{PULL_SCRIPT} leaves no history in local-copy/. If you only need to read or analyse the component, use "
    f"`bash {MIRROR_SCRIPT} --reason \"<why>\" <componentId>` instead and read the file from local-copy/. "
    "If you pulled it into active-development/ to modify and push it, mirror the same component as well "
    "(before the change and again after the push)."
)


def main(call):
    if call.tool != "Bash":
        return False
    command = call.tool_input.get("command", "")
    if PULL_SCRIPT not in command:
        return False
    cwd = call.cwd
    if is_boomi_workspace(cwd) and resolve(cwd, "pull_mode")[0] == "mirror":
        hook_io.context(call, "PreToolUse", call.wording(ADVICE))
        return True
    return False


if __name__ == "__main__":
    sys.exit(hook_io.run(main, permission_hook=False))

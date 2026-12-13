#!/usr/bin/env python3
"""The two hook formats the boomi-conventions hooks speak: Claude Code and Cursor.

This is the only module that knows the formats. The hooks get a Call with Claude Code's names (tool "Bash",
tool_input keys file_path / content / command / old_string / new_string / edits) and answer through deny(),
context() and finish().

Cursor mode is on when the hook is started with --cursor (the plugin's cursor-hooks.json always passes it) or
when the payload has cursor_version. In Cursor mode:
  - a permission hook (preToolUse, beforeShellExecution) always prints a decision: Cursor blocks the action when
    such a hook prints something that is not valid JSON, so "no objection" is NO_OBJECTION, never empty output;
  - any error inside the hook ends as "no objection" too: the hooks never block work because of their own bug;
  - the texts name skills without the plugin prefix (Cursor skills have none).
In Claude Code mode nothing changes: no objection is no output.

Debug dump: every hook appends the raw payload it received, one JSON line per call, to the file named by
BOOMI_HOOK_DEBUG or, without the variable, to hook-debug.jsonl in the user-level settings directory
(~/.config/boomi-skills/) when that file exists; create it to switch the dump on, delete it to switch it off.
It is how the payload shapes Cursor does not document (the Write tool's tool_input) are checked on a real Cursor.
"""
import json
import os
import sys

from workflow_settings import user_file

DEBUG_FILE = "hook-debug.jsonl"

NO_OBJECTION = {"permission": "allow"}
CURSOR_FLAG = "--cursor"
CURSOR_TOOLS = {"Shell": "Bash"}
CURSOR_WORDING = (
    ("boomi-conventions:", ""),
    ("bc-integration:boomi-integration", "boomi-integration"),
    ("the workspace CLAUDE.md", "the project instructions (AGENTS.md, Cursor rules, CLAUDE.md)"),
)


class Call:
    """One hook call, in Claude Code's terms whatever the tool that made it."""

    def __init__(self, data, cursor):
        self.cursor = cursor
        self.event = str(data.get("hook_event_name") or "")
        tool = data.get("tool_name")
        tool_input = data.get("tool_input")
        tool_input = dict(tool_input) if isinstance(tool_input, dict) else {}
        if cursor:
            tool = CURSOR_TOOLS.get(tool, tool)
            if not tool and isinstance(data.get("command"), str):   # beforeShellExecution: the command is top-level
                tool, tool_input = "Bash", {"command": data["command"]}
            for claude_key, cursor_key in (("file_path", "path"), ("content", "contents")):
                if claude_key not in tool_input and cursor_key in tool_input:
                    tool_input[claude_key] = tool_input[cursor_key]
        self.tool = tool if isinstance(tool, str) else ""
        self.tool_input = tool_input
        self.cwd = _cwd(data, cursor)

    def wording(self, text):
        """A text written for Claude Code, in the words of the tool that called."""
        if self.cursor:
            for claude, cursor in CURSOR_WORDING:
                text = text.replace(claude, cursor)
        return text


def _cwd(data, cursor):
    candidates = [data.get("cwd")]
    if cursor:
        roots = data.get("workspace_roots")
        candidates += [roots[0] if isinstance(roots, list) and roots else None,
                       os.environ.get("CURSOR_PROJECT_DIR")]
    for c in candidates:
        if isinstance(c, str) and c:
            return c
    return os.getcwd()


def _dump(raw, argv):
    try:
        path = os.environ.get("BOOMI_HOOK_DEBUG")
        if not path:
            path = os.path.join(os.path.dirname(user_file()), DEBUG_FILE)
            if not os.path.isfile(path):
                return
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"hook": os.path.basename(argv[0]), "argv": argv[1:], "payload": raw}) + "\n")
    except OSError:
        pass


def read(argv=None, stdin=None):
    """The Call for this run, or None in Claude Code mode when stdin is not a JSON object (nothing to do)."""
    argv = sys.argv if argv is None else argv
    raw = (sys.stdin if stdin is None else stdin).read()
    _dump(raw, argv)
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    valid = isinstance(data, dict)
    cursor = CURSOR_FLAG in argv[1:] or (valid and "cursor_version" in data)
    if not valid and not cursor:
        return None
    return Call(data if valid else {}, cursor)


def _emit(obj, out):
    json.dump(obj, out or sys.stdout)


def deny(call, reason, out=None):
    if call.cursor:
        _emit({"permission": "deny", "user_message": reason, "agent_message": reason}, out)
    else:
        _emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                      "permissionDecisionReason": reason}}, out)


def context(call, event, text, out=None):
    """Add text to the agent's context; event is the Claude Code event name."""
    if call.cursor:
        _emit({"additional_context": text}, out)
    else:
        _emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, out)


def finish(cursor, permission_hook, out=None):
    """What a hook prints when it has nothing to say."""
    if cursor:
        _emit(NO_OBJECTION if permission_hook else {}, out)


def run(main, permission_hook, session_hook=False):
    """Run main(call) -> True when it printed an answer. Returns the exit code, always 0 in Cursor mode."""
    cursor = CURSOR_FLAG in sys.argv[1:]
    try:
        call = read()
        if call is None:
            if session_hook:               # Claude Code SessionStart with no usable payload: the cwd is enough
                call = Call({}, False)
            else:
                return 0
        cursor = call.cursor
        if not main(call):
            finish(cursor, permission_hook)
    except Exception:
        if not cursor:
            raise
        finish(True, permission_hook)
    return 0

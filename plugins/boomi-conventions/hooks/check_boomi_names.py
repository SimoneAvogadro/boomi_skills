#!/usr/bin/env python3
"""PreToolUse guard for the Boomi naming conventions of the boomi-conventions plugin.

Runs only in a Boomi workspace (see session_context.is_boomi_workspace) where the user chose the house naming
(setting naming = "house" at the project or user level, see workflow_settings.py), and only on Boomi component XML
files (a <bns:Component> element); every other file is left alone. Denies a tool call that would introduce,
in a Boomi component XML:
  - a dynamic process / document property named DPP_* / DDP_* (convention: PP_* / D_*);
  - a passthrough-start process (subprocess) whose name does not start with "[S] " or "[UT] ".

Only names *introduced* by the call are checked: names already present in the file on disk, or in
any other component XML of the workspace (active-development/), are left alone, so pulled components
and the components that read or set their properties keep working. Names listed in .boomi-naming-allow
(one per line, in the project directory) are always accepted.

Reads the hook JSON from stdin; prints a deny decision as JSON on stdout, nothing otherwise. With --cursor it
reads and answers in Cursor's hook format (see hook_io.py), where "nothing" is an explicit allow.
"""
import os
import re
import shlex
import sys

import hook_io
from session_context import is_boomi_workspace
from workflow_settings import resolve

PROPERTY_RE = re.compile(r"\b(DPP|DDP)_[A-Za-z0-9_]+")
COMPONENT_RE = re.compile(r"<(?:bns:)?Component\b[^>]*>", re.S)
ATTR_RE = r'\b{}="([^"]*)"'
CREATE_SCRIPTS = ("boomi-component-create.sh",)
ALLOW_FILE = ".boomi-naming-allow"
WORKSPACE_DIR = "active-development"
FIX = {"DPP": "PP", "DDP": "D"}


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def allowed_names(cwd):
    text = read_text(os.path.join(cwd or ".", ALLOW_FILE))
    return {line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")}


def property_names(text):
    return {m.group(0) for m in PROPERTY_RE.finditer(text)}


def workspace_property_names(cwd, skip):
    """DPP_/DDP_ names already used by the component XMLs of the workspace, except the file `skip`."""
    names = set()
    root = os.path.join(cwd or ".", WORKSPACE_DIR)
    for dirpath, _, files in os.walk(root):
        for f in files:
            path = os.path.join(dirpath, f)
            if f.endswith(".xml") and os.path.abspath(path) != os.path.abspath(skip):
                names |= property_names(read_text(path))
    return names


def component_attr(text, name):
    m = COMPONENT_RE.search(text)
    if not m:
        return None
    a = re.search(ATTR_RE.format(name), m.group(0))
    return a.group(1) if a else None


def is_subprocess(text):
    return component_attr(text, "type") == "process" and "<passthroughaction" in text


def is_component(text):
    return COMPONENT_RE.search(text) is not None


def problems(new_text, old_text, allow, existing=lambda: set()):
    """Return the list of violations introduced by new_text compared with old_text.

    existing() gives the names already used elsewhere in the workspace (called only when needed)."""
    found = []
    new_props = property_names(new_text) - property_names(old_text) - allow
    if new_props:
        new_props -= existing()
    for name in sorted(new_props):
        prefix, rest = name.split("_", 1)
        found.append(f"property {name}: use {FIX[prefix]}_{rest}")
    name = component_attr(new_text, "name")
    if (name is not None and is_subprocess(new_text) and name not in allow
            and not name.startswith(("[S] ", "[UT] "))
            and name != component_attr(old_text, "name")):
        found.append(f'subprocess "{name}" (passthrough start): name it "[S] {name}"')
    return found


def candidate_texts(tool, tool_input, cwd):
    """Yield (path, new_text, old_text) for the XML the call writes or creates."""
    if tool in ("Write", "Edit", "MultiEdit"):
        path = tool_input.get("file_path", "")
        if not path.endswith(".xml"):
            return
        if not os.path.isabs(path):   # relative to the workspace, not to the directory the hook runs in
            path = os.path.join(cwd or ".", path)
        old = read_text(path)
        if tool == "Write" and "content" in tool_input:
            yield path, tool_input.get("content", ""), old
            return
        if tool == "Write" and not ("edits" in tool_input or "old_string" in tool_input):
            return   # a write whose new text the hook was not given (Cursor): nothing to judge
        edits = tool_input.get("edits") or [tool_input]
        new = old
        for e in edits:
            o, n = e.get("old_string", ""), e.get("new_string", "")
            new = new.replace(o, n) if e.get("replace_all") else new.replace(o, n, 1)
        yield path, new, old
    elif tool == "Bash":
        command = tool_input.get("command", "")
        if not any(s in command for s in CREATE_SCRIPTS):
            return
        try:
            tokens = shlex.split(command)
        except ValueError:
            tokens = command.split()
        for tok in tokens:
            if tok.endswith(".xml"):
                path = tok if os.path.isabs(tok) else os.path.join(cwd or ".", tok)
                yield path, read_text(path), ""   # a created component is new as a whole


def main(call):
    cwd = call.cwd
    if not is_boomi_workspace(cwd):
        return False
    if resolve(cwd, "naming")[0] != "house":   # Companion naming chosen, or not chosen yet: nothing is enforced
        return False
    allow = allowed_names(cwd)
    issues = []
    for path, new, old in candidate_texts(call.tool, call.tool_input, cwd):
        if not is_component(new):
            continue
        existing = lambda p=path: workspace_property_names(cwd, p)
        issues += [f"{os.path.basename(path)}: {p}" for p in problems(new, old, allow, existing)]
    if issues:
        reason = ("Boomi naming conventions (skill boomi-coding-conventions, they override the DPP_/DDP_ "
                  "names of the Boomi Companion examples):\n- " + "\n- ".join(issues) +
                  "\nRename every occurrence (set and read) and retry. A name fixed outside the workspace "
                  "(set or read by a process that is not here, agreed with another team, read by a library) "
                  f"must not be renamed: add it to {ALLOW_FILE} in the project directory, retry, and tell the "
                  "user which names you added.")
        hook_io.deny(call, call.wording(reason))
        return True
    return False


if __name__ == "__main__":
    sys.exit(hook_io.run(main, permission_hook=True))

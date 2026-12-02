#!/usr/bin/env python3
"""boomi-workflow-mode.py — show or record the working-mode choices of the boomi-conventions plugin.

LOCAL ONLY: reads and writes two small JSON files, never talks to Boomi.

  python3 boomi-workflow-mode.py show
  python3 boomi-workflow-mode.py set <naming|pull_mode> <mode> --scope <project|user> --explained
  python3 boomi-workflow-mode.py unset <naming|pull_mode> --scope <project|user>

  naming     house | companion      pull_mode  mirror | companion
  --scope project   writes ./.boomi-workflow (this project or customer; run from the workspace directory)
  --scope user      writes ~/.config/boomi-skills/workflow.json (every project of this user)
  --explained       states that the difference from the Boomi Companion was explained to the user and
                    the user chose: `set` refuses to run without it.

The project level wins over the user level. See hooks/workflow_settings.py for the file format.
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks"))
import workflow_settings as ws  # noqa: E402


def write(path, data):
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def show(cwd):
    for setting in ws.SETTINGS:
        mode, scope = ws.resolve(cwd, setting)
        if mode:
            print(f"{setting}: {mode} (from the {scope} level: {ws.scope_file(scope, cwd)})")
        else:
            print(f"{setting}: not chosen yet")
        for scope in ws.SCOPES:
            value = ws.mode_in(ws.load(ws.scope_file(scope, cwd)), setting)
            print(f"  {scope}: {value or '-'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("show")
    for name in ("set", "unset"):
        p = sub.add_parser(name)
        p.add_argument("setting", choices=sorted(ws.SETTINGS))
        if name == "set":
            p.add_argument("mode")
            p.add_argument("--explained", action="store_true")
        p.add_argument("--scope", choices=ws.SCOPES, required=True)
    a = ap.parse_args()
    cwd = os.getcwd()

    if a.command == "show":
        show(cwd)
        return 0

    path = ws.scope_file(a.scope, cwd)
    data = ws.load(path)
    if os.path.exists(path) and not data and os.path.getsize(path) > 0:
        sys.exit(f"ERROR: {path} exists but is not a JSON object: fix or remove it by hand")
    if a.command == "set":
        if a.mode not in ws.SETTINGS[a.setting]:
            sys.exit(f"ERROR: {a.setting} must be one of: {', '.join(ws.SETTINGS[a.setting])}")
        if not a.explained:
            sys.exit("ERROR: --explained is required: explain the difference from the Boomi Companion to the "
                     "user and let them choose the mode and the scope, then run again with --explained")
        data[a.setting] = {"mode": a.mode, "difference_explained": True,
                           "set_on": datetime.date.today().isoformat()}
    else:
        data.pop(a.setting, None)
    write(path, data)
    print(f"Wrote {path}")
    show(cwd)
    return 0


if __name__ == "__main__":
    sys.exit(main())

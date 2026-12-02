#!/usr/bin/env python3
"""Working-mode choices of the boomi-conventions plugin, kept at two levels.

Two independent settings, each chosen by the user after the difference from the Boomi Companion was explained:
  naming     house      PP_ / D_ / [S] / [UT] (the plugin's conventions, enforced by the naming guard)
             companion  the Companion's own names (DPP_ / DDP_), no guard
  pull_mode  mirror     components are downloaded with boomi-mirror.sh into the git repo local-copy/
             companion  plain boomi-component-pull.sh into active-development/

Levels, the first that has a valid value wins:
  project    <workspace>/.boomi-workflow                  (can be committed: applies to this project or customer)
  user       ~/.config/boomi-skills/workflow.json         (applies to every project of this user)
A setting with no valid value at either level is "not chosen yet": nothing is enforced and the agent asks.

File format (JSON), the same at both levels:
  {"naming": {"mode": "house", "difference_explained": true, "set_on": "2026-12-02"},
   "pull_mode": {"mode": "mirror", "difference_explained": true, "set_on": "2026-12-02"}}
"""
import json
import os

SETTINGS = {"naming": ("house", "companion"), "pull_mode": ("mirror", "companion")}
PROJECT_FILE = ".boomi-workflow"
SCOPES = ("project", "user")


def user_file():
    """Path of the user-level file. BOOMI_SKILLS_CONFIG_DIR overrides the directory (used by the tests)."""
    base = os.environ.get("BOOMI_SKILLS_CONFIG_DIR")
    if not base:
        config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        base = os.path.join(config, "boomi-skills")
    return os.path.join(base, "workflow.json")


def scope_file(scope, cwd):
    return os.path.join(cwd or ".", PROJECT_FILE) if scope == "project" else user_file()


def load(path):
    """The file as a dict; {} when it is missing, unreadable or not a JSON object."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def mode_in(data, setting):
    entry = data.get(setting)
    mode = entry.get("mode") if isinstance(entry, dict) else None
    return mode if mode in SETTINGS[setting] else None


def resolve(cwd, setting):
    """(mode, scope) of a setting: the project level wins over the user level; (None, None) if not chosen."""
    for scope in SCOPES:
        mode = mode_in(load(scope_file(scope, cwd)), setting)
        if mode:
            return mode, scope
    return None, None

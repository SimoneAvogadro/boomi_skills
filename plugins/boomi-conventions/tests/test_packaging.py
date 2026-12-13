"""The Claude Code and Cursor packagings of the three plugins say the same thing.

Run: python3 -m unittest discover -s plugins/boomi-conventions/tests
"""
import json
import os
import re
import unittest

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(PLUGIN))
PLUGINS = ("boomi-conventions", "boomi-unit-testing", "boomi-companion-known-bugs")


def load(*parts):
    with open(os.path.join(REPO, *parts), encoding="utf-8") as f:
        return json.load(f)


class ManifestsTest(unittest.TestCase):
    def test_plugin_manifests_agree(self):
        for name in PLUGINS:
            claude = load("plugins", name, ".claude-plugin", "plugin.json")
            cursor = load("plugins", name, ".cursor-plugin", "plugin.json")
            for key in ("name", "version", "description"):
                self.assertEqual(cursor[key], claude[key], f"{name}: {key}")
            self.assertEqual(cursor["name"], name)

    def test_marketplaces_list_the_same_plugins(self):
        claude = load(".claude-plugin", "marketplace.json")
        cursor = load(".cursor-plugin", "marketplace.json")
        self.assertEqual([p["name"] for p in cursor["plugins"]], [p["name"] for p in claude["plugins"]])
        self.assertEqual(sorted(p["name"] for p in cursor["plugins"]), sorted(PLUGINS))
        self.assertEqual(cursor["name"], claude["name"])
        self.assertEqual(cursor["owner"]["name"], claude["owner"]["name"])
        for p in cursor["plugins"]:
            self.assertEqual(p["source"], f"plugins/{p['name']}")
            self.assertTrue(os.path.isfile(os.path.join(REPO, p["source"], ".cursor-plugin", "plugin.json")))

    def test_only_conventions_has_hooks(self):
        self.assertEqual(load("plugins", "boomi-conventions", ".cursor-plugin", "plugin.json")["hooks"],
                         "hooks/cursor-hooks.json")
        for name in PLUGINS[1:]:
            self.assertNotIn("hooks", load("plugins", name, ".cursor-plugin", "plugin.json"))

    def test_every_plugin_has_skills(self):
        for name in PLUGINS:
            skills = os.path.join(REPO, "plugins", name, "skills")
            self.assertTrue(any(os.path.isfile(os.path.join(skills, d, "SKILL.md")) for d in os.listdir(skills)))


class CursorHooksFileTest(unittest.TestCase):
    def setUp(self):
        self.hooks = load("plugins", "boomi-conventions", "hooks", "cursor-hooks.json")

    def test_version_and_events(self):
        self.assertEqual(self.hooks["version"], 1)
        self.assertEqual(sorted(self.hooks["hooks"]),
                         ["beforeShellExecution", "postToolUse", "preToolUse", "sessionStart"])

    def test_commands_run_existing_scripts_in_cursor_mode(self):
        expected = {"sessionStart": "session_context.py", "preToolUse": "check_boomi_names.py",
                    "beforeShellExecution": "check_boomi_names.py", "postToolUse": "check_boomi_pull.py"}
        for event, entries in self.hooks["hooks"].items():
            self.assertEqual(len(entries), 1, event)
            self.assertEqual(entries[0]["command"], f"python3 hooks/{expected[event]} --cursor")
            self.assertTrue(os.path.isfile(os.path.join(PLUGIN, "hooks", expected[event])))
            self.assertNotIn("failClosed", entries[0])   # a broken hook must never block Cursor

    def test_matchers(self):
        h = self.hooks["hooks"]
        self.assertEqual(h["preToolUse"][0]["matcher"], "Write")
        self.assertEqual(h["postToolUse"][0]["matcher"], "Shell")
        matcher = h["beforeShellExecution"][0]["matcher"]
        self.assertEqual(matcher, r"boomi-component-create\.sh")
        self.assertTrue(re.search(matcher, "bash /x/scripts/boomi-component-create.sh a.xml"))
        self.assertFalse(re.search(matcher, "bash /x/scripts/boomi-component-pull.sh"))
        self.assertNotIn("matcher", h["sessionStart"][0])

    def test_claude_hooks_file_is_still_claude(self):
        claude = load("plugins", "boomi-conventions", "hooks", "hooks.json")
        self.assertEqual(sorted(claude["hooks"]), ["PreToolUse", "SessionStart"])
        self.assertNotIn("--cursor", json.dumps(claude))


if __name__ == "__main__":
    unittest.main()

"""Tests for the boomi-conventions hooks in Cursor's hook format (see hooks/hook_io.py).

Run: python3 -m unittest discover -s plugins/boomi-conventions/tests
"""
import json
import os
import subprocess
import sys
import unittest

from test_hooks import HOOKS, Workspace, process_xml

ALLOW = {"permission": "allow"}
BAD = process_xml("[S] X", prop="DPP_A")
GOOD = process_xml("[S] X", prop="PP_A")


def run_raw(script, stdin, config_dir, args=("--cursor",), env=None):
    """Run a hook with raw stdin text; returns (parsed stdout or None, return code)."""
    p = subprocess.run([sys.executable, os.path.join(HOOKS, script), *args], input=stdin,
                       capture_output=True, text=True,
                       env={**os.environ, "BOOMI_SKILLS_CONFIG_DIR": config_dir, **(env or {})})
    return (json.loads(p.stdout) if p.stdout.strip() else None), p.returncode


class CursorWorkspace(Workspace):
    def cursor(self, script, payload, cwd=True, **kw):
        if cwd:
            payload = {"cwd": self.cwd, **payload}
        out, code = run_raw(script, json.dumps(payload), self.config, **kw)
        self.assertEqual(code, 0)
        return out

    def path(self, name="p.xml"):
        return os.path.join(self.cwd, name)

    def put(self, name, text):
        with open(self.path(name), "w", encoding="utf-8") as f:
            f.write(text)
        return self.path(name)

    def write(self, tool_input, **kw):
        return self.cursor("check_boomi_names.py", {"tool_name": "Write", "tool_input": tool_input}, **kw)

    def assertDenied(self, out, fragment="PP_A"):
        self.assertEqual(out["permission"], "deny")
        self.assertIn(fragment, out["agent_message"])
        self.assertEqual(out["agent_message"], out["user_message"])


class CursorNamesTest(CursorWorkspace):
    def setUp(self):
        super().setUp()
        self.set_project(naming="house")

    def test_write_with_dpp_is_denied(self):
        self.assertDenied(self.write({"file_path": self.path(), "content": BAD}))

    def test_write_path_contents_keys(self):
        self.assertDenied(self.write({"path": self.path(), "contents": BAD}))

    def test_write_edit_shape(self):
        p = self.put("p.xml", GOOD)
        self.assertDenied(self.write({"file_path": p, "old_string": "PP_A", "new_string": "DPP_A"}))

    def test_relative_path_is_read_from_the_workspace(self):
        """A legacy name already in the file is not new, also when the tool gives the path relative to the
        workspace (the hook itself runs in the plugin directory)."""
        legacy = process_xml("Foo", prop="DPP_OLD")
        os.makedirs(os.path.join(self.cwd, "active-development", "process"))
        rel = os.path.join("active-development", "process", "p.xml")
        self.put(rel, legacy)
        self.assertEqual(self.write({"path": rel, "contents": legacy + " "}), ALLOW)
        self.assertEqual(self.write({"path": rel, "old_string": "<shapes>", "new_string": "<shapes> "}), ALLOW)
        self.assertDenied(self.write({"path": rel, "contents": legacy.replace("DPP_OLD", "DPP_NEW")}), "PP_NEW")

    def test_write_conforming_prints_allow(self):
        self.assertEqual(self.write({"file_path": self.path(), "content": GOOD}), ALLOW)

    def test_write_unknown_shape_prints_allow(self):
        self.assertEqual(self.write({"target": self.path(), "text": BAD}), ALLOW)

    def test_write_path_without_content_prints_allow(self):
        self.put("p.xml", BAD)   # already on disk: a write the hook cannot see must not be judged from the old file
        self.assertEqual(self.write({"file_path": self.path()}), ALLOW)

    def test_not_a_workspace_prints_allow(self):
        os.rmdir(os.path.join(self.cwd, "active-development"))
        self.assertEqual(self.write({"file_path": self.path(), "content": BAD}), ALLOW)

    def test_malformed_stdin_prints_allow(self):
        self.assertEqual(run_raw("check_boomi_names.py", "not json", self.config), (ALLOW, 0))

    def test_empty_stdin_prints_allow(self):
        self.assertEqual(run_raw("check_boomi_names.py", "", self.config), (ALLOW, 0))

    def test_payload_not_an_object_prints_allow(self):
        self.assertEqual(run_raw("check_boomi_names.py", "[1, 2]", self.config), (ALLOW, 0))

    def test_shell_create_denied_before_shell_execution(self):
        self.put("bad.xml", BAD)
        out = self.cursor("check_boomi_names.py", {"hook_event_name": "beforeShellExecution",
                                                   "command": "bash x/boomi-component-create.sh bad.xml"})
        self.assertDenied(out)

    def test_shell_create_denied_pre_tool_use(self):
        self.put("bad.xml", BAD)
        out = self.cursor("check_boomi_names.py", {"tool_name": "Shell", "tool_input": {
            "command": "bash x/boomi-component-create.sh bad.xml"}})
        self.assertDenied(out)

    def test_shell_other_command_prints_allow(self):
        out = self.cursor("check_boomi_names.py", {"hook_event_name": "beforeShellExecution", "command": "ls"})
        self.assertEqual(out, ALLOW)

    def test_cwd_from_workspace_roots(self):
        out = self.cursor("check_boomi_names.py", {"workspace_roots": [self.cwd], "tool_name": "Write",
                                                   "tool_input": {"file_path": self.path(), "content": BAD}},
                          cwd=False)
        self.assertDenied(out)

    def test_cwd_from_cursor_project_dir(self):
        out = self.cursor("check_boomi_names.py", {"tool_name": "Write",
                                                   "tool_input": {"file_path": self.path(), "content": BAD}},
                          cwd=False, env={"CURSOR_PROJECT_DIR": self.cwd})
        self.assertDenied(out)

    def test_detected_without_flag(self):
        out = self.cursor("check_boomi_names.py", {"cursor_version": "9.9", "tool_name": "Write",
                                                   "tool_input": {"file_path": self.path(), "content": BAD}},
                          args=())
        self.assertDenied(out)

    def test_claude_mode_unchanged_without_flag(self):
        out = self.cursor("check_boomi_names.py", {"tool_name": "Write",
                                                   "tool_input": {"file_path": self.path(), "content": GOOD}},
                          args=())
        self.assertIsNone(out)   # Claude Code: no objection is no output

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads everything")
    def test_internal_error_prints_allow(self):
        # the workspace scan (os.walk) meets a directory named like a component file: open() raises
        os.makedirs(os.path.join(self.cwd, "active-development", "trap.xml"))
        os.mkdir(os.path.join(self.cwd, ".boomi-naming-allow"))
        self.assertDenied(self.write({"file_path": self.path(), "content": BAD}))  # unreadable inputs are skipped
        out, code = run_raw("check_boomi_names.py", json.dumps({
            "cwd": self.cwd, "tool_name": "Write", "tool_input": {"file_path": 7, "content": BAD}}), self.config)
        self.assertEqual((out, code), (ALLOW, 0))   # a payload that makes the hook raise ends as no objection


class CursorNamesNotChosenTest(CursorWorkspace):
    def test_naming_not_chosen_prints_allow(self):
        self.assertEqual(self.write({"file_path": self.path(), "content": BAD}), ALLOW)


class CursorPullTest(CursorWorkspace):
    PULL = {"tool_name": "Shell", "tool_input": {"command": "bash s/boomi-component-pull.sh --component-id x"}}

    def test_pull_reminder(self):
        self.set_project(pull_mode="mirror")
        text = self.cursor("check_boomi_pull.py", self.PULL)["additional_context"]
        self.assertIn("boomi-mirror.sh", text)
        self.assertIn("skill boomi-local-mirror", text)
        self.assertNotIn("boomi-conventions:", text)

    def test_other_command_prints_empty_object(self):
        self.set_project(pull_mode="mirror")
        out = self.cursor("check_boomi_pull.py", {"tool_name": "Shell", "tool_input": {"command": "ls"}})
        self.assertEqual(out, {})

    def test_companion_mode_prints_empty_object(self):
        self.set_project(pull_mode="companion")
        self.assertEqual(self.cursor("check_boomi_pull.py", self.PULL), {})

    def test_malformed_stdin_prints_empty_object(self):
        self.assertEqual(run_raw("check_boomi_pull.py", "{", self.config), ({}, 0))


class CursorSessionTest(CursorWorkspace):
    def test_session_message_when_nothing_chosen(self):
        out = self.cursor("session_context.py", {"hook_event_name": "sessionStart",
                                                 "workspace_roots": [self.cwd]}, cwd=False)
        text = out["additional_context"]
        self.assertIn("boomi-workflow-setup", text)
        self.assertNotIn("boomi-conventions:", text)
        self.assertNotIn("hookSpecificOutput", out)

    def test_not_a_workspace_prints_empty_object(self):
        os.rmdir(os.path.join(self.cwd, "active-development"))
        self.assertEqual(self.cursor("session_context.py", {}), {})

    def test_session_cursor_wording(self):
        self.set_project(naming="house", pull_mode="mirror")
        text = self.cursor("session_context.py", {})["additional_context"]
        self.assertIn("AGENTS.md", text)
        self.assertIn("boomi-integration", text)
        self.assertNotIn("bc-integration:", text)
        self.assertNotIn("boomi-conventions:", text)
        self.assertIn("boomi-mirror.sh", text)

    def test_claude_wording_unchanged(self):
        self.set_project(naming="house")
        out = self.cursor("session_context.py", {}, args=())
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("bc-integration:boomi-integration", text)
        self.assertIn("the workspace CLAUDE.md", text)
        self.assertNotIn("AGENTS.md", text)


class DebugDumpTest(CursorWorkspace):
    def test_debug_dump(self):
        dump = os.path.join(self.dir.name, "dump dir", "hooks.jsonl")
        os.mkdir(os.path.dirname(dump))
        payload = {"tool_name": "Write", "tool_input": {"file_path": self.path(), "content": GOOD}}
        self.cursor("check_boomi_names.py", payload, env={"BOOMI_HOOK_DEBUG": dump})
        with open(dump, encoding="utf-8") as f:
            lines = [json.loads(line) for line in f]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["hook"], "check_boomi_names.py")
        self.assertEqual(json.loads(lines[0]["payload"]), {"cwd": self.cwd, **payload})

    def test_debug_dump_switched_on_by_a_file(self):
        """Without the variable (a desktop app is not started from a shell): the file hook-debug.jsonl in the
        user-level settings directory, when it exists, receives the dump."""
        payload = {"tool_name": "Write", "tool_input": {"file_path": self.path(), "content": GOOD}}
        env = {"BOOMI_HOOK_DEBUG": ""}
        self.cursor("check_boomi_names.py", payload, env=env)
        self.assertEqual(os.listdir(self.config), [])            # no file, no dump: it is never created
        dump = os.path.join(self.config, "hook-debug.jsonl")
        open(dump, "w").close()
        self.cursor("check_boomi_names.py", payload, env=env)
        self.cursor("session_context.py", {}, env=env)
        with open(dump, encoding="utf-8") as f:
            self.assertEqual([json.loads(line)["hook"] for line in f], ["check_boomi_names.py", "session_context.py"])

    def test_debug_dump_unwritable_is_ignored(self):
        out = self.write({"file_path": self.path(), "content": GOOD},
                         env={"BOOMI_HOOK_DEBUG": os.path.join(self.dir.name, "missing", "x.jsonl")})
        self.assertEqual(out, ALLOW)


if __name__ == "__main__":
    unittest.main()

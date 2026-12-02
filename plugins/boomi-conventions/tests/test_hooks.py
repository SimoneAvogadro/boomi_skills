"""Tests for the boomi-conventions hooks (run: python3 -m unittest discover -s plugins/boomi-conventions/tests)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(PLUGIN, "hooks")
MODE_SCRIPT = os.path.join(PLUGIN, "scripts", "boomi-workflow-mode.py")


def process_xml(name, start="<passthroughaction/>", prop="PP_BATCH_ID"):
    return (f'<?xml version="1.0" encoding="UTF-8"?><bns:Component xmlns:bns="http://api.platform.boomi.com/" '
            f'componentId="" name="{name}" type="process" version="1"><bns:object><process><shapes>'
            f'<shape shapetype="start"><configuration>{start}</configuration></shape>'
            f'<shape shapetype="documentproperties"><documentproperty propertyId="process.{prop}"/></shape>'
            f'</shapes></process></bns:object></bns:Component>')


def run(script, payload, config_dir):
    """Run a hook with the user-level settings in config_dir (never the real ~/.config)."""
    out = subprocess.run([sys.executable, os.path.join(HOOKS, script)], input=json.dumps(payload),
                         capture_output=True, text=True, check=True,
                         env={**os.environ, "BOOMI_SKILLS_CONFIG_DIR": config_dir}).stdout
    return json.loads(out) if out.strip() else None


def settings(naming=None, pull_mode=None):
    return {k: {"mode": v, "difference_explained": True, "set_on": "2026-01-01"}
            for k, v in (("naming", naming), ("pull_mode", pull_mode)) if v}


class Workspace(unittest.TestCase):
    """A temporary Boomi workspace (cwd) and a temporary user-level settings directory (config)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cwd = os.path.join(self.dir.name, "ws")
        self.config = os.path.join(self.dir.name, "config")
        os.makedirs(os.path.join(self.cwd, "active-development"))
        os.mkdir(self.config)

    def tearDown(self):
        self.dir.cleanup()

    def set_project(self, **kw):
        with open(os.path.join(self.cwd, ".boomi-workflow"), "w", encoding="utf-8") as f:
            json.dump(settings(**kw), f)

    def set_user(self, **kw):
        with open(os.path.join(self.config, "workflow.json"), "w", encoding="utf-8") as f:
            json.dump(settings(**kw), f)

    def hook(self, script, payload):
        return run(script, {"cwd": self.cwd, **payload}, self.config)

    def session(self):
        result = self.hook("session_context.py", {})
        return result["hookSpecificOutput"]["additionalContext"] if result else None


class CheckNamesTest(Workspace):
    def setUp(self):
        super().setUp()
        self.set_project(naming="house")

    def path(self, name="p.xml"):
        return os.path.join(self.cwd, name)

    def write_call(self, content, name="p.xml"):
        return self.hook("check_boomi_names.py", {"tool_name": "Write",
                                                  "tool_input": {"file_path": self.path(name), "content": content}})

    def reason(self, result):
        self.assertIsNotNone(result)
        out = result["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def test_conforming_subprocess_passes(self):
        self.assertIsNone(self.write_call(process_xml("[S] Load orders")))

    def test_new_dpp_is_denied_with_fix(self):
        reason = self.reason(self.write_call(process_xml("[S] Load orders", prop="DPP_BATCH_ID")))
        self.assertIn("use PP_BATCH_ID", reason)

    def test_new_ddp_is_denied_with_fix(self):
        xml = process_xml("[S] X").replace("process.PP_BATCH_ID", "dynamicdocument.DDP_SEGMENT")
        self.assertIn("use D_SEGMENT", self.reason(self.write_call(xml)))

    def test_subprocess_without_prefix_is_denied(self):
        self.assertIn('"[S] Load orders"', self.reason(self.write_call(process_xml("Load orders"))))

    def test_ut_process_and_main_process_pass(self):
        self.assertIsNone(self.write_call(process_xml("[UT] Load orders - ok")))
        self.assertIsNone(self.write_call(process_xml("Orders listener", start="<noaction/>")))

    def test_existing_names_in_pulled_component_are_kept(self):
        old = process_xml("Legacy sub", prop="DPP_OLD")
        with open(self.path(), "w", encoding="utf-8") as f:
            f.write(old)
        # rewriting the pulled file with a change elsewhere: DPP_OLD and the old name are not new
        self.assertIsNone(self.write_call(old.replace('version="1"', 'version="2"')))
        edit = self.hook("check_boomi_names.py", {"tool_name": "Edit", "tool_input": {
            "file_path": self.path(), "old_string": "process.DPP_OLD", "new_string": "process.DPP_NEW"}})
        self.assertIn("use PP_NEW", self.reason(edit))

    def test_allow_file(self):
        with open(os.path.join(self.cwd, ".boomi-naming-allow"), "w", encoding="utf-8") as f:
            f.write("# agreed with team X\nDPP_SHARED\n")
        self.assertIsNone(self.write_call(process_xml("[S] X", prop="DPP_SHARED")))

    def test_name_used_elsewhere_in_workspace_is_kept(self):
        # a pulled parent sets DPP_ORDER_ID: a new [S] or [UT] that reads it must keep the name
        os.mkdir(os.path.join(self.cwd, "active-development", "process"))
        with open(os.path.join(self.cwd, "active-development", "process", "parent.xml"), "w", encoding="utf-8") as f:
            f.write(process_xml("Orders listener", start="<noaction/>", prop="DPP_ORDER_ID"))
        self.assertIsNone(self.write_call(process_xml("[S] Load orders", prop="DPP_ORDER_ID")))
        self.assertIn("use PP_OTHER", self.reason(self.write_call(process_xml("[S] Load orders", prop="DPP_OTHER"))))

    def test_outside_boomi_workspace_ignored(self):
        os.rmdir(os.path.join(self.cwd, "active-development"))
        self.assertIsNone(self.write_call(process_xml("Load orders", prop="DPP_X")))

    def test_xml_that_is_not_a_component_ignored(self):
        self.assertIsNone(self.write_call('<?xml version="1.0"?><config><key>DPP_X</key></config>', name="pom.xml"))

    def test_non_xml_and_other_commands_ignored(self):
        self.assertIsNone(self.write_call("DPP_X", name="notes.md"))
        self.assertIsNone(self.hook("check_boomi_names.py", {"tool_name": "Bash",
                                                             "tool_input": {"command": "ls DPP_X.xml"}}))

    def test_create_script_checks_whole_file(self):
        with open(self.path(), "w", encoding="utf-8") as f:
            f.write(process_xml("Sub", prop="DPP_X"))
        result = self.hook("check_boomi_names.py", {"tool_name": "Bash", "tool_input": {
            "command": "bash scripts/boomi-component-create.sh p.xml"}})
        reason = self.reason(result)
        self.assertIn("use PP_X", reason)
        self.assertIn('"[S] Sub"', reason)


class NamingSettingTest(Workspace):
    """The naming guard follows the naming setting: project level, then user level, else nothing enforced."""
    BAD = process_xml("Load orders", prop="DPP_X")

    def denied(self):
        result = self.hook("check_boomi_names.py", {"tool_name": "Write", "tool_input": {
            "file_path": os.path.join(self.cwd, "p.xml"), "content": self.BAD}})
        return result is not None

    def test_not_chosen_yet_enforces_nothing(self):
        self.assertFalse(self.denied())

    def test_house_at_user_level_enforces(self):
        self.set_user(naming="house")
        self.assertTrue(self.denied())

    def test_companion_at_user_level_enforces_nothing(self):
        self.set_user(naming="companion")
        self.assertFalse(self.denied())

    def test_project_level_wins_over_user_level(self):
        self.set_user(naming="house")
        self.set_project(naming="companion")
        self.assertFalse(self.denied())
        self.set_user(naming="companion")
        self.set_project(naming="house")
        self.assertTrue(self.denied())

    def test_invalid_or_broken_file_counts_as_not_chosen(self):
        self.set_project(naming="strict")
        self.assertFalse(self.denied())
        with open(os.path.join(self.cwd, ".boomi-workflow"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.set_user(naming="house")          # the broken project file does not hide the user level
        self.assertTrue(self.denied())


class PullAdviceTest(Workspace):
    PULL = {"tool_name": "Bash", "tool_input": {
        "command": "bash /x/scripts/boomi-component-pull.sh --component-id abc"}}

    def test_mirror_mode_advises_and_never_denies(self):
        self.set_project(pull_mode="mirror")
        out = self.hook("check_boomi_pull.py", self.PULL)["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", out)
        self.assertIn("boomi-mirror.sh", out["additionalContext"])

    def test_silent_when_companion_or_not_chosen(self):
        self.assertIsNone(self.hook("check_boomi_pull.py", self.PULL))
        self.set_user(pull_mode="companion")
        self.assertIsNone(self.hook("check_boomi_pull.py", self.PULL))

    def test_silent_for_the_mirror_script_and_other_commands(self):
        self.set_user(pull_mode="mirror")
        for command in ("bash /x/scripts/boomi-mirror.sh --reason r abc", "ls"):
            self.assertIsNone(self.hook("check_boomi_pull.py", {"tool_name": "Bash",
                                                               "tool_input": {"command": command}}))
        self.assertIsNone(self.hook("check_boomi_pull.py", {"tool_name": "Write", "tool_input": {
            "file_path": "notes.md", "content": "boomi-component-pull.sh"}}))

    def test_silent_outside_boomi_workspace(self):
        self.set_user(pull_mode="mirror")
        os.rmdir(os.path.join(self.cwd, "active-development"))
        self.assertIsNone(self.hook("check_boomi_pull.py", self.PULL))


class SessionContextTest(Workspace):
    def test_nothing_outside_boomi_workspace(self):
        self.set_user(naming="house", pull_mode="mirror")
        os.rmdir(os.path.join(self.cwd, "active-development"))
        self.assertIsNone(self.session())

    def test_env_with_boomi_variables_is_a_workspace(self):
        os.rmdir(os.path.join(self.cwd, "active-development"))
        with open(os.path.join(self.cwd, ".env"), "w", encoding="utf-8") as f:
            f.write("BOOMI_ACCOUNT_ID=x\n")
        self.assertIsNotNone(self.session())

    def test_not_chosen_yet_asks_for_both(self):
        ctx = self.session()
        self.assertIn("not chosen yet", ctx)
        self.assertIn("naming conventions", ctx)
        self.assertIn("how components are downloaded", ctx)
        self.assertIn("boomi-workflow-setup", ctx)
        self.assertIn("this project only or to all their projects", ctx)
        self.assertNotIn("take precedence", ctx)

    def test_house_and_mirror_state_the_rules_without_asking(self):
        self.set_project(naming="house", pull_mode="mirror")
        ctx = self.session()
        self.assertIn("take precedence", ctx)
        self.assertIn("boomi-mirror.sh", ctx)
        self.assertIn("chosen for this project", ctx)
        self.assertNotIn("not chosen yet", ctx)

    def test_companion_for_both_says_nothing(self):
        self.set_user(naming="companion", pull_mode="companion")
        self.assertIsNone(self.session())

    def test_only_the_missing_setting_is_asked(self):
        self.set_user(naming="house")
        ctx = self.session()
        self.assertIn("take precedence", ctx)
        self.assertIn("how components are downloaded", ctx)
        self.assertNotIn("naming conventions (house", ctx)

    def test_mirror_inherited_from_user_says_local_copy_is_missing(self):
        self.set_user(naming="companion", pull_mode="mirror")
        self.assertIn("no local-copy/ yet", self.session())
        os.makedirs(os.path.join(self.cwd, "local-copy", ".git"))
        ctx = self.session()
        self.assertIn("default for all projects", ctx)
        self.assertNotIn("no local-copy/ yet", ctx)


class ModeScriptTest(Workspace):
    def mode(self, *args, ok=True):
        r = subprocess.run([sys.executable, MODE_SCRIPT, *args], cwd=self.cwd, capture_output=True, text=True,
                           env={**os.environ, "BOOMI_SKILLS_CONFIG_DIR": self.config})
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        return r.stdout + r.stderr

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def test_set_project_and_user_levels_independently(self):
        self.mode("set", "naming", "house", "--scope", "user", "--explained")
        self.mode("set", "pull_mode", "mirror", "--scope", "project", "--explained")
        user = self.read(os.path.join(self.config, "workflow.json"))
        project = self.read(os.path.join(self.cwd, ".boomi-workflow"))
        self.assertEqual(user["naming"]["mode"], "house")
        self.assertTrue(user["naming"]["difference_explained"])
        self.assertNotIn("pull_mode", user)
        self.assertEqual(project["pull_mode"]["mode"], "mirror")
        out = self.mode("show")
        self.assertIn("naming: house (from the user level", out)
        self.assertIn("pull_mode: mirror (from the project level", out)
        self.assertIn("take precedence", self.session())     # the hooks read what the script wrote

    def test_set_keeps_the_other_setting_of_the_same_file(self):
        self.mode("set", "naming", "house", "--scope", "project", "--explained")
        self.mode("set", "pull_mode", "companion", "--scope", "project", "--explained")
        project = self.read(os.path.join(self.cwd, ".boomi-workflow"))
        self.assertEqual((project["naming"]["mode"], project["pull_mode"]["mode"]), ("house", "companion"))

    def test_set_refuses_without_explained_and_bad_mode(self):
        self.assertIn("--explained is required", self.mode("set", "naming", "house", "--scope", "user", ok=False))
        self.mode("set", "naming", "mirror", "--scope", "user", "--explained", ok=False)
        self.assertFalse(os.path.exists(os.path.join(self.config, "workflow.json")))

    def test_unset_falls_back_to_the_other_level(self):
        self.mode("set", "naming", "house", "--scope", "user", "--explained")
        self.mode("set", "naming", "companion", "--scope", "project", "--explained")
        self.assertIn("naming: companion", self.mode("show"))
        self.assertIn("naming: house", self.mode("unset", "naming", "--scope", "project"))

    def test_refuses_to_overwrite_a_broken_file(self):
        with open(os.path.join(self.cwd, ".boomi-workflow"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.mode("set", "naming", "house", "--scope", "project", "--explained", ok=False)


if __name__ == "__main__":
    unittest.main()

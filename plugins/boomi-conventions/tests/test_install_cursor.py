"""install-cursor.sh links the plugins into Cursor's local plugin directory. Nothing outside a temp dir is touched.

Run: python3 -m unittest discover -s plugins/boomi-conventions/tests
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(PLUGIN))
INSTALL = os.path.join(REPO, "install-cursor.sh")
PLUGINS = ("boomi-companion-known-bugs", "boomi-conventions", "boomi-unit-testing")
MARKER = ".installed-by-boomi-skills"


class InstallCursorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home dir")
        self.dir = os.path.join(self.home, "Application Support", "plugins", "local")   # spaces, not created yet
        os.makedirs(self.home)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("BOOMI_COMPANION_SCRIPTS", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME")}
        self.env["HOME"] = self.home

    def tearDown(self):
        self.tmp.cleanup()

    def install(self, *args, ok=True, explicit_dir=True):
        cmd = ["bash", INSTALL, *args] + (["--dir", self.dir] if explicit_dir else [])
        p = subprocess.run(cmd, capture_output=True, text=True, env=self.env, cwd=self.tmp.name)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def at(self, *parts):
        return os.path.join(self.dir, *parts)

    def assertLinked(self, name):
        self.assertTrue(os.path.islink(self.at(name)), name)
        self.assertEqual(os.path.realpath(self.at(name)), os.path.realpath(os.path.join(REPO, "plugins", name)))

    def manifest(self, name):
        with open(self.at(name, ".cursor-plugin", "plugin.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_default_links_the_three_plugins(self):
        out = self.install()
        self.assertEqual(sorted(os.listdir(self.dir)), list(PLUGINS))
        for name in PLUGINS:
            self.assertLinked(name)
        self.assertEqual(self.manifest("boomi-conventions")["hooks"], "hooks/cursor-hooks.json")
        self.assertIn("Reload Cursor", out)

    def test_default_directory_is_under_home(self):
        self.install(explicit_dir=False)
        local = os.path.join(self.home, ".cursor", "plugins", "local")
        self.assertEqual(sorted(os.listdir(local)), list(PLUGINS))

    def test_second_run_changes_nothing(self):
        self.install()
        self.install()
        for name in PLUGINS:
            self.assertLinked(name)

    def test_no_hooks(self):
        self.install("--no-hooks")
        conv = self.at("boomi-conventions")
        self.assertFalse(os.path.islink(conv))
        self.assertTrue(os.path.isfile(os.path.join(conv, MARKER)))
        manifest = self.manifest("boomi-conventions")
        self.assertNotIn("hooks", manifest)
        self.assertEqual(manifest["name"], "boomi-conventions")
        self.assertFalse(os.path.exists(os.path.join(conv, "hooks")))   # Cursor's default hooks/hooks.json too
        self.assertTrue(os.path.isfile(os.path.join(conv, "skills", "boomi-local-mirror", "SKILL.md")))
        # the skills find the scripts two levels above their base directory
        self.assertTrue(os.path.isfile(os.path.join(conv, "skills", "boomi-local-mirror", "..", "..", "scripts",
                                                    "boomi-mirror.sh")))
        self.assertLinked("boomi-unit-testing")
        self.assertLinked("boomi-companion-known-bugs")

    def test_no_hooks_then_default_puts_the_hooks_back(self):
        self.install("--no-hooks")
        self.install()
        self.assertLinked("boomi-conventions")

    def test_no_hooks_twice(self):
        self.install("--no-hooks")
        self.install("--no-hooks")
        self.assertNotIn("hooks", self.manifest("boomi-conventions"))

    def test_default_then_no_hooks_leaves_the_clone_untouched(self):
        self.install()
        self.install("--no-hooks")
        self.assertFalse(os.path.islink(self.at("boomi-conventions")))
        self.assertTrue(os.path.isfile(os.path.join(REPO, "plugins", "boomi-conventions", "hooks", "hooks.json")))
        self.assertFalse(os.path.exists(os.path.join(REPO, "plugins", "boomi-conventions", MARKER)))

    def test_uninstall(self):
        for mode in ((), ("--no-hooks",)):
            with self.subTest(mode=mode):
                self.install(*mode)
                self.install("--uninstall")
                self.assertEqual(os.listdir(self.dir), [])
                self.assertTrue(os.path.isdir(os.path.join(REPO, "plugins", "boomi-conventions", "skills")))
                self.assertTrue(os.path.isfile(os.path.join(REPO, "plugins", "boomi-conventions", "scripts",
                                                            "boomi-mirror.sh")))

    def test_uninstall_when_nothing_is_installed(self):
        self.install("--uninstall")
        self.assertFalse(os.path.exists(self.dir))

    def test_foreign_directory_is_left_alone(self):
        os.makedirs(self.at("boomi-conventions"))
        keep = self.at("boomi-conventions", "mine.txt")
        open(keep, "w").close()
        out = self.install(ok=False)
        self.assertIn("boomi-conventions", out)
        self.assertTrue(os.path.isfile(keep))
        self.assertLinked("boomi-unit-testing")          # the others are still installed
        self.install("--no-hooks", ok=False)
        self.assertTrue(os.path.isfile(keep))
        self.install("--uninstall", ok=False)
        self.assertTrue(os.path.isfile(keep))
        self.assertFalse(os.path.lexists(self.at("boomi-unit-testing")))

    def test_file_added_to_the_no_hooks_directory_is_kept(self):
        self.install("--no-hooks")
        keep = self.at("boomi-conventions", "notes.txt")
        open(keep, "w").close()
        self.install("--uninstall", ok=False)
        self.assertTrue(os.path.isfile(keep))
        # nothing was taken apart: the plugin still works, and is still recognised once the file is gone
        self.assertTrue(os.path.isfile(self.at("boomi-conventions", "skills", "boomi-local-mirror", "SKILL.md")))
        self.assertNotIn("hooks", self.manifest("boomi-conventions"))
        os.remove(keep)
        self.install("--uninstall")
        self.assertEqual(os.listdir(self.dir), [])

    def test_linked_manifest_directory_is_not_followed(self):
        """A --no-hooks directory whose .cursor-plugin was replaced by a link (to the clone's, say): removing
        through it would delete a manifest that is not the script's. A stand-in directory plays the clone."""
        self.install("--no-hooks")
        conv = self.at("boomi-conventions")
        os.remove(os.path.join(conv, ".cursor-plugin", "plugin.json"))
        os.rmdir(os.path.join(conv, ".cursor-plugin"))
        real = os.path.join(self.tmp.name, "real manifest dir")
        os.mkdir(real)
        open(os.path.join(real, "plugin.json"), "w").close()
        os.symlink(real, os.path.join(conv, ".cursor-plugin"))
        self.install("--uninstall", ok=False)
        self.assertTrue(os.path.isfile(os.path.join(real, "plugin.json")))

    def test_no_hooks_without_jq_keeps_the_current_install(self):
        self.install()
        tools = os.path.join(self.tmp.name, "bin")
        os.mkdir(tools)
        for tool in ("bash", "sh", "awk", "basename", "dirname", "readlink", "rm", "rmdir", "mkdir", "ln", "sed",
                     "sort", "ls", "tail", "cut", "cat", "python3", "git"):
            os.symlink(shutil.which(tool), os.path.join(tools, tool))
        self.env["PATH"] = tools
        out = self.install("--no-hooks", ok=False)
        self.assertIn("jq", out)
        for name in PLUGINS:
            self.assertLinked(name)

    def test_foreign_symlink_is_left_alone(self):
        os.makedirs(self.dir)
        other = os.path.join(self.tmp.name, "other")
        os.mkdir(other)
        os.symlink(other, self.at("boomi-unit-testing"))
        self.install(ok=False)
        self.assertEqual(os.path.realpath(self.at("boomi-unit-testing")), os.path.realpath(other))

    def test_unknown_option(self):
        self.assertIn("--bogus", self.install("--bogus", ok=False))
        self.assertFalse(os.path.exists(self.dir))

    def test_warns_when_the_companion_is_missing_and_not_when_it_is_there(self):
        self.assertIn("Boomi Companion not found", self.install())
        d = os.path.join(self.home, ".cursor", "skills", "boomi-integration", "scripts")
        os.makedirs(d)
        open(os.path.join(d, "boomi-common.sh"), "w").close()
        self.assertNotIn("Boomi Companion not found", self.install())


if __name__ == "__main__":
    unittest.main()

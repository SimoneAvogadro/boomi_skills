"""Where the mirror scripts look for the Boomi Companion (scripts/companion-path.sh). Offline.

Run: python3 -m unittest discover -s plugins/boomi-conventions/tests
"""
import os
import subprocess
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
A = "aaaaaaaa-0000-0000-0000-000000000001"


class CompanionPathTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.dir.name, "home dir")      # a space, as in "Application Support"
        self.ws = os.path.join(self.dir.name, "work space")
        os.makedirs(self.home)
        os.makedirs(self.ws)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("BOOMI_COMPANION_SCRIPTS", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME")}
        self.env["HOME"] = self.home

    def tearDown(self):
        self.dir.cleanup()

    def companion(self, *parts, common=True):
        """A fake Companion scripts directory at <parts>/boomi-integration/scripts."""
        d = os.path.join(*parts, "boomi-integration", "scripts")
        os.makedirs(d)
        if common:
            open(os.path.join(d, "boomi-common.sh"), "w").close()
        return d

    def cache(self, version):
        d = os.path.join(self.home, ".claude", "plugins", "cache", "boomi-companion", "bc-integration", version,
                         "skills", "boomi-integration", "scripts")
        os.makedirs(d)
        return d

    def find(self):
        p = subprocess.run(["bash", "-c", 'set -euo pipefail; source "$0/companion-path.sh"; companion_scripts_dir "$1"',
                            SCRIPTS, self.ws], capture_output=True, text=True, env=self.env)
        return p.returncode, p.stdout.strip()

    def test_nothing_installed(self):
        self.assertEqual(self.find(), (1, ""))

    def test_cursor_user_skills(self):
        d = self.companion(self.home, ".cursor", "skills")
        self.assertEqual(self.find(), (0, d))

    def test_agents_user_skills(self):
        d = self.companion(self.home, ".agents", "skills")
        self.assertEqual(self.find(), (0, d))

    def test_claude_standalone_and_opencode_skills(self):
        for parts in ((self.home, ".claude", "skills"), (self.home, ".opencode", "skills"),
                      (self.home, ".config", "opencode", "skills"), (self.ws, ".cursor", "skills")):
            with self.subTest(parts=parts[1:]):
                d = self.companion(*parts)
                self.assertEqual(self.find(), (0, d))
                os.remove(os.path.join(d, "boomi-common.sh"))

    def test_xdg_config_home(self):
        self.env["XDG_CONFIG_HOME"] = os.path.join(self.dir.name, "xdg")
        d = self.companion(self.env["XDG_CONFIG_HOME"], "opencode", "skills")
        self.assertEqual(self.find(), (0, d))

    def test_workspace_wins_over_home(self):
        self.companion(self.home, ".cursor", "skills")
        d = self.companion(self.ws, ".agents", "skills")
        self.assertEqual(self.find(), (0, d))

    def test_directory_without_common_is_skipped(self):
        self.companion(self.home, ".cursor", "skills", common=False)
        d = self.companion(self.home, ".agents", "skills")
        self.assertEqual(self.find(), (0, d))

    def test_claude_cache_wins_over_standalone(self):
        self.companion(self.home, ".cursor", "skills")
        self.companion(self.ws, ".agents", "skills")
        d = self.cache("1.0.116")
        self.assertEqual(self.find(), (0, d))

    def test_newest_cache_version(self):
        self.cache("1.0.9")
        d = self.cache("1.0.116")
        self.cache("1.0.20")
        self.assertEqual(self.find(), (0, d))

    def test_claude_config_dir(self):
        self.env["CLAUDE_CONFIG_DIR"] = os.path.join(self.dir.name, "claude cfg")
        d = os.path.join(self.env["CLAUDE_CONFIG_DIR"], "plugins", "cache", "m", "bc-integration", "2.0.0",
                         "skills", "boomi-integration", "scripts")
        os.makedirs(d)
        self.assertEqual(self.find(), (0, d))

    def test_variable_wins_over_everything(self):
        self.cache("1.0.116")
        self.companion(self.home, ".cursor", "skills")
        self.env["BOOMI_COMPANION_SCRIPTS"] = "/some/where else"
        self.assertEqual(self.find(), (0, "/some/where else"))

    def script(self, name, *args):
        open(os.path.join(self.ws, ".env"), "w").close()
        return subprocess.run(["bash", os.path.join(SCRIPTS, name), *args], cwd=self.ws, capture_output=True,
                              text=True, env=self.env)

    def test_mirror_says_where_it_looked(self):
        p = self.script("boomi-mirror.sh", "--dry-run", "--reason", "r", A)
        self.assertEqual(p.returncode, 1)
        self.assertIn("Boomi Companion scripts not found. Looked in:", p.stderr)
        self.assertIn(os.path.join(self.home, ".cursor", "skills", "boomi-integration", "scripts"), p.stderr)
        self.assertIn(os.path.join(self.ws, ".agents", "skills", "boomi-integration", "scripts"), p.stderr)
        self.assertIn("BOOMI_COMPANION_SCRIPTS", p.stderr)

    def test_deployed_says_where_it_looked(self):
        p = self.script("boomi-deployed.sh", "--out", os.path.join(self.dir.name, "out"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("Boomi Companion scripts not found. Looked in:", p.stderr)
        self.assertIn(".cursor/skills/boomi-integration/scripts", p.stderr)

    def test_mirror_uses_the_project_given(self):
        """--project is the workspace whose .cursor/skills is searched, not the directory the script runs from."""
        d = self.companion(self.ws, ".cursor", "skills")
        elsewhere = os.path.join(self.dir.name, "elsewhere")
        os.mkdir(elsewhere)
        open(os.path.join(self.ws, ".env"), "w").close()
        p = subprocess.run(["bash", os.path.join(SCRIPTS, "boomi-mirror.sh"), "--project", self.ws, "--dry-run",
                            "--reason", "r", A], cwd=elsewhere, capture_output=True, text=True, env=self.env)
        self.assertIn(f"Skill script not found: {d}/boomi-version-history.sh", p.stderr)   # found, stubs incomplete


if __name__ == "__main__":
    unittest.main()

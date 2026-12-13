"""The shell scripts must run with the bash 3.2 that macOS ships (Cursor users on a Mac).

There is no bash 3.2 where these tests run, so this is a static check of the constructs that bash 3.2 lacks or
treats differently; the behaviour of the scripts is covered by test_scripts.py with the bash at hand.

Run: python3 -m unittest discover -s plugins/boomi-conventions/tests
"""
import glob
import os
import re
import unittest

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(PLUGIN))
FILES = sorted(glob.glob(os.path.join(PLUGIN, "scripts", "*.sh")) + glob.glob(os.path.join(REPO, "*.sh")))

BASH4 = {
    r"\bdeclare\s+-[a-zA-Z]*A": "associative arrays (declare -A)",
    r"\b(mapfile|readarray)\b": "mapfile / readarray",
    r"\$\{[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?(,,?|\^\^?)[^}]*\}": "case conversion ${x,,} / ${x^^}",
    r"\|&": "|& pipes",
    r"&>>": "&>> redirection",
    r"\b(local|declare)\s+-[a-zA-Z]*n\b": "namerefs",
    r"\bcoproc\b": "coproc",
    r"\[\[\s+-v\s": "[[ -v var ]]",
}
ARRAY = re.compile(r'"\$\{([A-Za-z_][A-Za-z0-9_]*)\[@\]\}"')


def code_lines(path):
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.lstrip().startswith("#"):
                yield n, line


class Bash32Test(unittest.TestCase):
    def test_scripts_are_checked(self):
        names = [os.path.basename(f) for f in FILES]
        for expected in ("boomi-mirror.sh", "boomi-deployed.sh", "companion-path.sh"):
            self.assertIn(expected, names)

    def test_no_bash4_constructs(self):
        found = [f"{os.path.basename(path)}:{n}: {what}" for path in FILES for n, line in code_lines(path)
                 for pattern, what in BASH4.items() if re.search(pattern, line)]
        self.assertEqual(found, [])

    def test_array_expansions_survive_an_empty_array(self):
        """With set -u, bash 3.2 fails on "${A[@]}" when A is empty: it must be ${A[@]+"${A[@]}"}."""
        found = []
        for path in FILES:
            for n, line in code_lines(path):
                for m in ARRAY.finditer(line):
                    guard = "${%s[@]+" % m.group(1)
                    if not line[:m.start()].endswith(guard):
                        found.append(f"{os.path.basename(path)}:{n}: {m.group(0)}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()

"""Offline tests for the mirror scripts: the Boomi Companion scripts are replaced by stubs, nothing talks to Boomi.

Run: python3 -m unittest discover -s plugins/boomi-conventions/tests
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
A = "aaaaaaaa-0000-0000-0000-000000000001"   # process, versions 1..3
B = "bbbbbbbb-0000-0000-0000-000000000002"   # map, version 1
PKG1 = "11111111-0000-0000-0000-000000000001"
PKG2 = "22222222-0000-0000-0000-000000000002"

# Fake account: componentId -> (type, [(version, name, modifiedBy, modifiedDate)])
ACCOUNT = {
    A: ("process", [(1, "Orders", "ann@example.com", "2026-01-01T10:00:00Z"),
                    (2, "Orders", "bob@example.com", "2026-02-01T10:00:00Z"),
                    (3, "Orders renamed", "ann@example.com", "2026-03-01T10:00:00Z")]),
    B: ("transform.map", [(1, "\tMap with tab", "bob@example.com", "2026-01-15T10:00:00Z")]),
}

VERSION_HISTORY_STUB = r'''#!/usr/bin/env bash
# stub of boomi-version-history.sh: prints the "Raw JSON:" line the mirror parses
set -euo pipefail
echo "version-history $*" >> "$STUB_LOG"
[[ "$1" == "--component-id" ]]
mkdir -p active-development/inventories
n=$(($(ls active-development/inventories | wc -l) + 1))
f="active-development/inventories/version_history_2026_${n}.json"
jq --arg cid "$2" '{result: [.[$cid][]]}' "$STUB_ACCOUNT" > "$f"
echo "Querying..."
echo "Raw JSON: $f"
'''
PULL_STUB = r'''#!/usr/bin/env bash
# stub of boomi-component-pull.sh: writes the XML and the sync-state side effect
set -euo pipefail
echo "pull $*" >> "$STUB_LOG"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --component-id) cid="$2"; shift 2 ;;
    --version) ver="$2"; shift 2 ;;
    --target-path) target="$2"; shift 2 ;;
    *) exit 9 ;;
  esac
done
type=$(jq -r --arg cid "$cid" '.[$cid][0].type' "$STUB_ACCOUNT")
printf '<?xml version="1.0"?>\n<bns:Component xmlns:bns="http://api.platform.boomi.com/" componentId="%s" version="%s" type="%s"><body v="%s"/></bns:Component>\n' \
  "$cid" "$ver" "$type" "$ver" > "$target"
mkdir -p active-development/.sync-state
jq -n --arg p "$target" '{file_path: $p}' > "active-development/.sync-state/$(basename "${target%.xml}").json"
'''
SEARCH_STUB = r'''#!/usr/bin/env bash
set -euo pipefail
echo "search $*" >> "$STUB_LOG"
mkdir -p active-development/inventories
f="active-development/inventories/component_search_2026_1.json"
jq '{records: [keys[] | {componentId: .}]}' "$STUB_ACCOUNT" > "$f"
echo "Found 2 components → $f"
'''
COMMON_STUB = r'''# stub of boomi-common.sh for boomi-deployed.sh: canned answers, every call logged
load_env() { :; }
require_env() { :; }
require_tools() { :; }
build_api_url() { echo "https://stub/$1"; }
boomi_api() {
  local method="" url=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      -X) method="$2"; shift 2 ;;
      -H|-d) shift 2 ;;
      *) url="$1"; shift ;;
    esac
  done
  echo "api $method ${url#https://stub/}" >> "$STUB_LOG"
  RESPONSE_CODE=200
  case "${url#https://stub/}" in
    Environment/query)         RESPONSE_BODY=$(cat "$STUB_API/environments.json") ;;
    DeployedPackage/query)     RESPONSE_BODY=$(cat "$STUB_API/deployed_1.json") ;;
    DeployedPackage/queryMore) RESPONSE_BODY=$(cat "$STUB_API/deployed_2.json") ;;
    PackagedComponentManifest/*) RESPONSE_BODY=$(cat "$STUB_API/manifest_${url##*/}.json") ;;
    *) RESPONSE_CODE=500; RESPONSE_BODY="unexpected" ;;
  esac
}
'''


def deployment(dep, env, pkg, root_version):
    return {"deploymentId": dep, "environmentId": env, "packageId": pkg, "packageVersion": "1.0",
            "componentId": A, "componentType": "process", "componentVersion": root_version,
            "deployedDate": "2026-03-02T08:00:00Z", "deployedBy": "ann@example.com", "active": True}


@unittest.skipUnless(shutil.which("jq") and shutil.which("git"), "jq and git are required")
class MirrorScriptsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        root = self.dir.name
        self.ws = os.path.join(root, "ws")
        self.stubs = os.path.join(root, "companion-scripts")
        self.api = os.path.join(root, "api")
        self.log = os.path.join(root, "calls.log")
        for d in (self.ws, self.stubs, self.api):
            os.mkdir(d)
        with open(os.path.join(self.ws, ".env"), "w") as f:
            f.write("BOOMI_ACCOUNT_ID=stub\n")
        for name, body in (("boomi-version-history.sh", VERSION_HISTORY_STUB), ("boomi-component-pull.sh", PULL_STUB),
                           ("boomi-component-search.sh", SEARCH_STUB), ("boomi-common.sh", COMMON_STUB)):
            with open(os.path.join(self.stubs, name), "w") as f:
                f.write(body)
        account = {cid: [{"componentId": cid, "type": typ, "version": v, "name": n, "modifiedBy": by,
                          "modifiedDate": date, "branchName": "main"} for v, n, by, date in versions]
                   for cid, (typ, versions) in ACCOUNT.items()}
        self.account = os.path.join(root, "account.json")
        with open(self.account, "w") as f:
            json.dump(account, f)
        self.env = {**os.environ, "BOOMI_COMPANION_SCRIPTS": self.stubs, "STUB_LOG": self.log,
                    "STUB_ACCOUNT": self.account, "STUB_API": self.api,
                    "GIT_COMMITTER_NAME": "Tester", "GIT_COMMITTER_EMAIL": "tester@example.com",
                    "GIT_AUTHOR_NAME": "Tester", "GIT_AUTHOR_EMAIL": "tester@example.com",
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        self.env.pop("BOOMI_DEFAULT_BRANCH_ID", None)

    def tearDown(self):
        self.dir.cleanup()

    # --- helpers ---
    def sh(self, script, *args, ok=True, cwd=None):
        cmd = ["bash", os.path.join(SCRIPTS, script)] if script.endswith(".sh") \
            else [sys.executable, "-I", os.path.join(SCRIPTS, script)]
        r = subprocess.run(cmd + list(args), cwd=cwd or self.ws, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def git(self, *args):
        return subprocess.run(["git", "-C", os.path.join(self.ws, "local-copy"), *args], env=self.env,
                              capture_output=True, text=True, check=True).stdout

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().splitlines()

    def leftovers(self):
        return [os.path.join(d, f) for d, _, files in os.walk(os.path.join(self.ws, "active-development"))
                for f in files]

    def versions_of(self, rel):
        out = self.git("log", "--reverse", "--format=%(trailers:key=Boomi-Version,valueonly,separator=)", "--", rel)
        return [int(v) for v in out.split()]

    # --- boomi-mirror.sh ---
    def test_mirror_commits_every_version_with_boomi_author_and_cleans_up(self):
        self.sh("boomi-mirror.sh", "--reason", "TICKET-1", A, B)
        self.assertEqual(self.versions_of(f"process/{A}.xml"), [1, 2, 3])
        self.assertEqual(self.versions_of(f"transform.map/{B}.xml"), [1])
        log = self.git("log", "-1", "--format=%an|%ad|%s%n%b", "--date=iso-strict", "--", f"process/{A}.xml")
        self.assertIn("ann@example.com|2026-03-01T10:00:00+00:00|Orders renamed v3", log)
        self.assertIn("Pulled-For: TICKET-1", log)
        self.assertIn(f"Boomi-Component-Id: {A}", log)
        with open(os.path.join(self.ws, "local-copy", f"process/{A}.xml")) as f:
            self.assertIn('version="3"', f.read())
        manifest = self.git("show", "HEAD:MANIFEST.tsv").splitlines()
        self.assertEqual(len(manifest), 3)
        self.assertTrue(all(len(row.split("\t")) == 8 for row in manifest))   # the TAB in a name is replaced
        self.assertEqual(self.leftovers(), [])                                # Companion side effects removed
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("Initialise the Boomi mirror", self.git("log", "--format=%s"))

    def test_mirror_only_runs_read_only_companion_scripts(self):
        self.sh("boomi-mirror.sh", "--reason", "r", "--folder", "Orders")
        kinds = {line.split()[0] for line in self.calls()}
        self.assertEqual(kinds, {"search", "version-history", "pull"})

    def test_second_run_downloads_nothing_and_dry_run_writes_nothing(self):
        out = self.sh("boomi-mirror.sh", "--dry-run", "--reason", "r", A)
        self.assertIn("to download: 3", out)
        self.assertFalse(os.path.exists(os.path.join(self.ws, "local-copy")))
        self.sh("boomi-mirror.sh", "--reason", "r", A)
        pulls = len([c for c in self.calls() if c.startswith("pull")])
        self.assertIn("0 new versions", self.sh("boomi-mirror.sh", "--reason", "r", A))
        self.assertEqual(len([c for c in self.calls() if c.startswith("pull")]), pulls)

    def test_sparse_takes_latest_plus_requested(self):
        self.sh("boomi-mirror.sh", "--sparse", "--reason", "r", f"{A}@1")
        self.assertEqual(self.versions_of(f"process/{A}.xml"), [1, 3])

    def test_project_option_and_missing_workspace(self):
        elsewhere = os.path.join(self.dir.name, "elsewhere")
        os.mkdir(elsewhere)
        self.assertIn(".env not found", self.sh("boomi-mirror.sh", "--reason", "r", A, ok=False, cwd=elsewhere))
        self.sh("boomi-mirror.sh", "--project", self.ws, "--reason", "r", B, cwd=elsewhere)
        self.assertTrue(os.path.isdir(os.path.join(self.ws, "local-copy", ".git")))
        self.assertFalse(os.path.exists(os.path.join(elsewhere, "local-copy")))

    def test_refuses_without_reason_or_companion(self):
        self.sh("boomi-mirror.sh", A, ok=False)
        self.env["BOOMI_COMPANION_SCRIPTS"] = os.path.join(self.dir.name, "nowhere")
        self.assertIn("Skill script not found", self.sh("boomi-mirror.sh", "--reason", "r", A, ok=False))

    # --- boomi-deployed.sh + boomi-tag-snapshots.py ---
    def deployed(self):
        """Two environments: TEST runs package 1 (A v3, B v1); PROD runs package 1 and package 2 (A v2)."""
        files = {
            "environments.json": {"result": [{"id": "env-test", "name": "TEST"},
                                             {"id": "env-prod", "name": "PROD Cloud"}]},
            "deployed_1.json": {"result": [deployment("d1", "env-test", PKG1, 3)], "queryToken": "more"},
            "deployed_2.json": {"result": [deployment("d2", "env-prod", PKG1, 3),
                                           deployment("d3", "env-prod", PKG2, 2)]},
            f"manifest_{PKG1}.json": {"componentInfo": [{"id": A, "version": 3}, {"id": B, "version": 1}]},
            f"manifest_{PKG2}.json": {"componentInfo": [{"id": A, "version": 2}]},
        }
        for name, data in files.items():
            with open(os.path.join(self.api, name), "w") as f:
                json.dump(data, f)
        out = os.path.join(self.dir.name, "deployed")
        self.sh("boomi-deployed.sh", "--out", out)
        return out

    def test_deployed_makes_only_the_three_read_only_calls(self):
        out = self.deployed()
        api = [c.split(" ", 1)[1] for c in self.calls() if c.startswith("api")]
        self.assertEqual(api, ["POST Environment/query", "POST DeployedPackage/query",
                               "POST DeployedPackage/queryMore", f"GET PackagedComponentManifest/{PKG1}",
                               f"GET PackagedComponentManifest/{PKG2}"])
        with open(os.path.join(out, "deployed.tsv")) as f:
            rows = f.read().splitlines()
        self.assertEqual(len(rows), 1 + 5)
        self.assertIn(f"PROD Cloud\tenv-prod\td3\t{PKG2}", "\n".join(rows))

    def test_deployed_gate_refuses_any_other_call(self):
        with open(os.path.join(SCRIPTS, "boomi-deployed.sh")) as f:
            source = f.read()
        gate = source[source.index("api_read() {"):source.index("# 1) Environments")]
        probe = ('die() { echo "ERROR: $*" >&2; exit 1; }\nboomi_api() { echo CALLED; }\n'
                 'build_api_url() { echo u; }\n' + gate + '\napi_read "$@"\n')
        def call(*args):
            return subprocess.run(["bash", "-c", probe, "probe", *args], capture_output=True, text=True)
        for args in (("POST", "DeployedPackage"), ("DELETE", "DeployedPackage/x"), ("POST", "PackagedComponent"),
                     ("POST", "Component/query"), ("GET", "PackagedComponentManifest/../Environment"),
                     ("POST", f"PackagedComponentManifest/{PKG1}")):
            r = call(*args)
            self.assertNotEqual(r.returncode, 0, args)
            self.assertNotIn("CALLED", r.stdout, args)
        self.assertIn("CALLED", call("GET", f"PackagedComponentManifest/{PKG1}").stdout)

    def scope_file(self, versions):
        path = os.path.join(self.dir.name, "scope.tsv")
        with open(path, "w") as f:
            f.write("".join(f"{cid}\t{v}\n" for cid, v in versions.items()))
        return path

    def test_snapshot_tags_in_english_with_exact_deployed_versions(self):
        out = self.deployed()
        self.sh("boomi-mirror.sh", "--reason", "snapshot", A, B)
        head = self.git("rev-parse", "HEAD").strip()
        args = ["--deployed-dir", out, "--scope", self.scope_file({A: 3, B: 1}), "--date", "2026-03-05",
                "--scope-note", "all folders except Demo"]
        dry = self.sh("boomi-tag-snapshots.py", *args, "--dry-run")
        self.assertIn("would tag platform/2026-03-05", dry)
        self.assertEqual(self.git("tag", "-l"), "")
        self.sh("boomi-tag-snapshots.py", *args)
        self.assertEqual(self.git("tag", "-l").split(),
                         ["deployed/PROD-Cloud/2026-03-05", "deployed/TEST/2026-03-05", "platform/2026-03-05"])
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), head)               # main did not move
        self.assertEqual(self.git("rev-parse", "platform/2026-03-05^{commit}").strip(), head)
        self.assertIn("Scope: all folders except Demo", self.git("tag", "-l", "-n9", "platform/2026-03-05"))
        prod = self.git("ls-tree", "-r", "--name-only", "deployed/PROD-Cloud/2026-03-05").split()
        self.assertEqual(sorted(prod), sorted(["DEPLOYED.tsv", "deployed_packages.json", f"process/{A}.xml",
                                               f"transform.map/{B}.xml", f"_other-versions/process/{A}~v2.xml"]))
        self.assertIn('version="2"',
                      self.git("show", f"deployed/PROD-Cloud/2026-03-05:_other-versions/process/{A}~v2.xml"))
        self.assertIn("Components deployed in PROD Cloud", self.git("tag", "-l", "-n9", "deployed/PROD-Cloud/2026-03-05"))
        self.assertIn("one of the tags already exists", self.sh("boomi-tag-snapshots.py", *args, ok=False))

    def test_snapshot_stops_when_the_mirror_is_behind(self):
        out = self.deployed()
        self.sh("boomi-mirror.sh", "--sparse", "--reason", "r", A, B)   # A v2 (deployed in PROD) is not mirrored
        args = ["--deployed-dir", out, "--date", "2026-03-05"]
        self.assertIn("deployed versions are not mirrored",
                      self.sh("boomi-tag-snapshots.py", *args, "--scope", self.scope_file({A: 3, B: 1}), ok=False))
        self.assertIn("not mirrored at their current version",
                      self.sh("boomi-tag-snapshots.py", *args, "--scope", self.scope_file({A: 4}), ok=False))
        self.assertEqual(self.git("tag", "-l"), "")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""boomi-tag-snapshots.py — LOCAL ONLY: tags the local-copy mirror. Never talks to Boomi.

Creates annotated git tags in <workspace>/local-copy/:
  platform/<date>             on main HEAD, after checking that every in-scope component
                              is mirrored at its current platform version (--scope file).
  deployed/<ENV>/<date>       one per environment with active deployments: a commit OFF main
                              (parent = main HEAD, no branch moves) whose tree holds exactly the
                              deployed component versions, same layout as main:
                                <type>/<componentId>.xml           highest deployed version
                                _other-versions/<type>/<id>~vN.xml other versions of the same
                                                                   component in other packages
                                DEPLOYED.tsv                       one row per deployment/component
                                deployed_packages.json             raw DeployedPackage records
Every blob comes from a mirror commit on main (trailers Boomi-Component-Id + Boomi-Version):
if a deployed version is not mirrored the script stops and lists what is missing.

Usage (run from the Boomi workspace, with python3 -I; or pass --project <dir>):
  python3 -I boomi-tag-snapshots.py --deployed-dir DIR --scope FILE --date YYYY-MM-DD
                                    [--scope-note TEXT] [--dry-run]
    DIR   output of boomi-deployed.sh (deployed.tsv, deployed_packages.json, environments.json)
    FILE  TSV <componentId><TAB><currentVersion> of the in-scope components
    TEXT  one line describing the scope (which folders are in, which are left out): it goes
          into the message of the platform/<date> tag
"""
import argparse, collections, csv, json, os, re, subprocess, sys

REPO = os.path.join(os.getcwd(), "local-copy")   # replaced in main() when --project is given


def git(*args, input=None, env=None):
    r = subprocess.run(["git", "-C", REPO, *args], input=input, capture_output=True, text=True,
                       env={**os.environ, **(env or {})})
    if r.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def die(msg):
    sys.exit(f"ERROR: {msg}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deployed-dir", required=True)
    ap.add_argument("--scope", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--scope-note", default="")
    ap.add_argument("--project", default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    global REPO
    if a.project:
        REPO = os.path.join(os.path.abspath(a.project), "local-copy")
    if not os.path.isdir(os.path.join(REPO, ".git")):
        die(f"{REPO} is not a git repo: run from the Boomi workspace or pass --project <dir>")
    if "\n" in a.scope_note:
        die("--scope-note must be a single line")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.date):
        die("--date must be YYYY-MM-DD")

    if git("status", "--porcelain").strip():
        die("local-copy has uncommitted changes")
    if git("rev-parse", "--abbrev-ref", "HEAD").strip() not in ("master", "main"):
        die("local-copy HEAD is not on the main branch")
    head = git("rev-parse", "HEAD").strip()

    # MANIFEST.tsv: current mirrored state on HEAD
    with open(os.path.join(REPO, "MANIFEST.tsv"), newline="") as f:
        manifest = {r["componentId"]: r for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)}

    # 1) platform: every in-scope component must be at its current version
    scope = {}
    with open(a.scope) as f:
        for line in f:
            if line.strip():
                cid, ver = line.rstrip("\n").split("\t")[:2]
                scope[cid] = int(ver)
    bad = [(c, v, manifest.get(c, {}).get("version")) for c, v in scope.items()
           if c not in manifest or int(manifest[c]["version"]) != v]
    if bad:
        for c, v, m in bad[:30]:
            print(f"  {c}: platform v{v}, mirrored {('v' + m) if m else 'none'}", file=sys.stderr)
        die(f"{len(bad)} in-scope components are not mirrored at their current version")
    print(f">> platform: all {len(scope)} in-scope components mirrored at current version")

    # 2) (componentId, version) -> blob, from the mirror commits on main
    log = git("log", "--format=%H%x09%(trailers:key=Boomi-Component-Id,valueonly,separator=)"
              "%x09%(trailers:key=Boomi-Version,valueonly,separator=)"
              "%x09%(trailers:key=Boomi-Type,valueonly,separator=)")
    commit_of = {}
    for line in log.splitlines():
        h, cid, ver, typ = (line.split("\t") + ["", "", ""])[:4]
        if cid and ver.isdigit():
            commit_of.setdefault((cid, int(ver)), (h, typ))

    with open(os.path.join(a.deployed_dir, "deployed.tsv"), newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    with open(os.path.join(a.deployed_dir, "deployed_packages.json")) as f:
        packages = json.load(f)

    missing = sorted({(r["componentId"], int(r["componentVersion"])) for r in rows} - set(commit_of))
    if missing:
        for c, v in missing[:30]:
            print(f"  missing {c} v{v}", file=sys.stderr)
        die(f"{len(missing)} deployed versions are not mirrored on main")

    def blob(cid, ver):
        h, typ = commit_of[(cid, ver)]
        return typ, git("rev-parse", f"{h}:{typ}/{cid}.xml").strip()

    def name_of(cid):
        return manifest.get(cid, {}).get("name", "")

    by_env = collections.defaultdict(list)
    for r in rows:
        by_env[r["envName"]].append(r)

    tags = []
    for env, erows in sorted(by_env.items()):
        envtag = re.sub(r"[^A-Za-z0-9._-]+", "-", env).strip("-")
        tag = f"deployed/{envtag}/{a.date}"
        versions = collections.defaultdict(set)
        for r in erows:
            versions[r["componentId"]].add(int(r["componentVersion"]))
        entries, path_of = [], {}
        for cid, vs in versions.items():
            top = max(vs)
            for v in sorted(vs):
                typ, sha = blob(cid, v)
                path = f"{typ}/{cid}.xml" if v == top else f"_other-versions/{typ}/{cid}~v{v}.xml"
                path_of[(cid, v)] = path
                entries.append(f"100644 blob {sha}\t{path}")
        # DEPLOYED.tsv enriched with names, types and the file path inside the snapshot
        cols = ["envName", "deploymentId", "deployedDate", "deployedBy", "rootId", "rootName",
                "rootType", "rootVersion", "packageId", "packageVersion",
                "componentId", "componentName", "componentType", "componentVersion", "path"]
        out = ["\t".join(cols)]
        for r in sorted(erows, key=lambda r: (name_of(r["rootId"]), r["deploymentId"],
                                              name_of(r["componentId"]))):
            cid, v = r["componentId"], int(r["componentVersion"])
            vals = {**r, "rootName": name_of(r["rootId"]), "componentName": name_of(cid),
                    "componentType": commit_of[(cid, v)][1], "path": path_of[(cid, v)]}
            out.append("\t".join(str(vals[c]) for c in cols))
        dep_sha = git("hash-object", "-w", "--stdin", input="\n".join(out) + "\n").strip()
        env_ids = {r["envId"] for r in erows}
        pk = [p for p in packages if p["environmentId"] in env_ids]
        pk_sha = git("hash-object", "-w", "--stdin", input=json.dumps(pk, indent=2) + "\n").strip()
        entries += [f"100644 blob {dep_sha}\tDEPLOYED.tsv", f"100644 blob {pk_sha}\tdeployed_packages.json"]

        multi = {c: vs for c, vs in versions.items() if len(vs) > 1}
        roots = sorted({(name_of(p["componentId"]) or p["componentId"], p["componentType"],
                         p["componentVersion"], p["deployedDate"][:10]) for p in pk})
        msg = [f"Components deployed in {env} at {a.date} (active deployments: {len(pk)}, "
               f"components: {len(versions)}, distinct versions: {len(entries) - 2}).", "",
               "Active deployments (root component, type, version, deployment date):"]
        msg += [f"  {n} [{t}] v{v} ({d})" for n, t, v, d in roots]
        if multi:
            msg += ["", f"{len(multi)} components are deployed in different versions in different packages:",
                    "the file in <type>/ is the highest version, the others are in _other-versions/:"]
            msg += [f"  {name_of(c) or c}: " + ", ".join(f"v{v}" for v in sorted(vs))
                    for c, vs in sorted(multi.items(), key=lambda kv: name_of(kv[0]))]
        msg += ["", "Commit off main (parent = HEAD of the mirror). Details in DEPLOYED.tsv."]
        tags.append((tag, entries, "\n".join(msg)))

    if git("tag", "-l", f"platform/{a.date}", *(t for t, _, _ in tags)).strip():
        die("one of the tags already exists")

    plat_msg = (f"Current platform version of all {len(scope)} in-scope components, at {a.date}.\n"
                + (f"Scope: {a.scope_note}\n" if a.scope_note else "")
                + "Out-of-scope files already in the mirror are at the last downloaded version "
                  "(see MANIFEST.tsv).")
    if a.dry_run:
        print(f">> would tag platform/{a.date} -> {head[:10]}")
    for tag, entries, msg in tags:
        print(f">> {tag}: {len(entries) - 2} files")
    if a.dry_run:
        for tag, _, msg in tags:
            print(f"\n--- {tag}\n{msg}")
        return

    git("tag", "-a", f"platform/{a.date}", head, "-m", plat_msg)
    print(f">> tagged platform/{a.date} -> {head[:10]}")
    idx = os.path.join(git("rev-parse", "--absolute-git-dir").strip(), "snapshot.index")
    for tag, entries, msg in tags:
        if os.path.exists(idx):
            os.remove(idx)
        env = {"GIT_INDEX_FILE": idx}
        git("update-index", "--index-info", input="\n".join(entries) + "\n", env=env)
        tree = git("write-tree", env=env).strip()
        os.remove(idx)
        commit = git("commit-tree", tree, "-p", head, "-m", msg.splitlines()[0], "-m",
                     "\n".join(msg.splitlines()[2:])).strip()
        git("tag", "-a", tag, commit, "-m", msg)
        print(f">> tagged {tag} -> {commit[:10]}")


if __name__ == "__main__":
    main()

# boomi-skills

Agent skills that add **a house way of working and unit testing** to Boomi development, for Claude Code, Cursor
and OpenCode.

> **An addition, not a replacement.** These skills sit on top of the official
> [Boomi Companion](https://github.com/OfficialBoomi/boomi-companion), which stays the reference for building,
> pushing, deploying and testing Boomi components. Install it first; use these alongside it.

## What you get

| Plugin | Version | Skill | In one line |
|---|---|---|---|
| `boomi-conventions` | 0.4.0 | `boomi-coding-conventions` | Naming rules: `PP_` / `D_` for dynamic properties, `[S]` for subprocesses, `[UT]` for unit tests, a `Unit test` folder next to the code. Where it differs from Companion's examples (`DPP_` / `DDP_`), these win. |
| | | `boomi-local-mirror` | Everything downloaded from Boomi is kept in `local-copy/`, a local git repo: one commit per Boomi version with the Boomi author and date, and dated tags for what is on the platform and what is deployed in each environment. Read-only towards Boomi. |
| | | `boomi-workflow-setup` | The two rows above differ from the Boomi default, so they are a choice: the agent explains the difference once, asks which mode and whether it holds for this project or for all the user's projects, and records the answer. |
| `boomi-unit-testing` | 1.3.0 | `boomi-unit-testing` | The strategy for unit tests that run inside Boomi: a `[UT]` process calls the `[S]` under test unchanged, and the run fails if a check fails. Build the tests, run them to full coverage, then fix the defects they find with non-regression tests; plus test environment and cleanup. |
| | | `boomi-unit-testing-database-operations` | Mocks the Database Legacy and V2 connectors at the JDBC level with [mockjdbc](https://github.com/SimoneAvogadro/mockjdbc): only the driver changes, through connection extensions; queries are answered with CSV data from Dynamic Process Properties, and the parameters of every INSERT, UPDATE, DELETE and stored procedure call are recorded for the `[UT]` to check; a statement can be made to fail with the `SQLException` you choose (a lost connection too). |
| `boomi-companion-known-bugs` | 0.2.0 | `boomi-companion-known-bugs-and-limitations` | Known bugs and limitations of the Boomi Companion, each with the Companion versions where it was seen, the correction and a check: when a newer Companion fixes one, the agent notices and the entry is removed. |

The `boomi-unit-testing` plugin has one skill per mocked connector next to the strategy; the database is the first.

Priority, from the lowest to the highest: the Boomi Companion (the same for everyone), these skills (specialised for
unit testing with agents, independent of the project), and project or customer skills, which win over everything.

## A choice, not a default

`boomi-conventions` changes two things compared with the Boomi Companion. Each one is off until the user, told the
difference, turns it on:

| Setting | House mode | Companion mode (Boomi default) | When it is on |
|---|---|---|---|
| `naming` | `house`: `PP_`, `D_`, `[S]`, `[UT]` | `companion`: `DPP_`, `DDP_`, no process prefixes | A hook refuses new non-conforming names |
| `pull_mode` | `mirror`: downloads go to the git repo `local-copy/` | `companion`: plain pull into `active-development/` | A hook reminds, it never refuses |

The answer is kept at two levels, and the project wins over the user:

- **project**: `.boomi-workflow` in the workspace (can be committed: the rule of that project or customer);
- **user**: `~/.config/boomi-skills/workflow.json` (the user's way of working, in every project).

While a setting is not chosen, nothing is enforced and the agent asks at the first operation on Boomi components.
To see or change the choice: `python3 plugins/boomi-conventions/scripts/boomi-workflow-mode.py show` (or ask the
agent). The hooks exist in Claude Code and Cursor; in OpenCode nothing is enforced and nothing is asked by itself.

Upgrading from 0.2.0: the naming guard was always on; it is now on only after `naming` is set to `house`. To keep
it everywhere without being asked:
`python3 <plugin>/scripts/boomi-workflow-mode.py set naming house --scope user --explained`.

The conventions and their reasons are written for people in [docs/CODING_CONVENTIONS.md](docs/CODING_CONVENTIONS.md).
What changed in each version of each plugin: [CHANGELOG.md](CHANGELOG.md).

## Install

| | Claude Code | Cursor (desktop app) | OpenCode |
|---|---|---|---|
| Skills | yes | yes | yes |
| Naming guard (refuses new non-conforming names) | yes | yes, see [Status](#cursor-status) | no: the conventions are text only |
| Pull reminder in mirror mode | before the pull | after the pull | no |
| Session message, working mode proposed | yes | yes | no: ask the agent, or run `boomi-workflow-mode.py show` |

All three need the Boomi Companion installed in the same tool, plus `python3`, `git` and `jq`.

### Claude Code

```text
/plugin marketplace add SimoneAvogadro/boomi_skills
/plugin install boomi-conventions@boomi-skills
/plugin install boomi-unit-testing@boomi-skills
/plugin install boomi-companion-known-bugs@boomi-skills
```

### Cursor

For the Cursor desktop app on macOS or Linux. The Boomi Companion is installed as Boomi documents for Cursor: its
skill cloned into `~/.cursor/skills/boomi-integration` (or `~/.agents/skills/boomi-integration`):

```bash
git clone https://github.com/OfficialBoomi/boomi-integration.git ~/.cursor/skills/boomi-integration
```

Then these plugins:

```bash
git clone https://github.com/SimoneAvogadro/boomi_skills.git ~/boomi_skills
~/boomi_skills/install-cursor.sh
```

Then reload Cursor. The script links the three plugins into `~/.cursor/plugins/local/`; keep the clone, the links
point into it.

| | |
|---|---|
| Update | `git -C ~/boomi_skills pull`, then reload Cursor (after `--no-hooks`, run the script again with `--no-hooks`) |
| Without hooks | `~/boomi_skills/install-cursor.sh --no-hooks`: skills and scripts only. Use it if a hook gets in your way; run the script again without the option to put the hooks back |
| Remove | `~/boomi_skills/install-cursor.sh --uninstall` |

A team on a Cursor Teams or Enterprise plan can import the repo as a team marketplace instead
(`.cursor-plugin/marketplace.json` is at the root).

<a id="cursor-status"></a>
**Status.** The Cursor support was built from Cursor's documentation and tested with simulated hook calls. It is
**not yet verified on a real Cursor**. Two things the documentation does not say, and the first run must show:

- whether the hook on file writes receives the new content. If it does not, a non-conforming name is still refused
  one step later, when `boomi-component-create.sh` is run on the file;
- whether a hook that allows a call makes Cursor skip its own approval of that call. The hooks answer "allow" only
  on file writes and on `boomi-component-create.sh` commands; no other command passes through them.

**First-run check** (five minutes, in a Boomi workspace):

1. Switch the hooks' debug dump on: `mkdir -p ~/.config/boomi-skills && touch ~/.config/boomi-skills/hook-debug.jsonl`.
   Open the workspace in Cursor and start an agent chat: the agent should state the working mode, or ask which one
   you want.
2. Ask the agent to run `ls`, then to edit a file: Cursor should ask for approval exactly as it did before the
   install. Do the same once in a project that has nothing to do with Boomi: the edit must go through.
3. Choose the house naming, then ask the agent to create a process with a property named `DPP_TEST`: the agent
   should be refused and told to use `PP_TEST`.
4. Send `~/.config/boomi-skills/hook-debug.jsonl` to the maintainer: it holds what Cursor really sent to the hooks
   (file paths, file contents and the fields Cursor adds to every call, such as your account's email address, so
   look at it first). Delete the file to switch the
   dump off.

If anything blocks your work: `install-cursor.sh --no-hooks`.

### OpenCode

Skills only. Clone the repo and add the clone's `plugins` directory to the `skills` list of `opencode.json`
(`~/.config/opencode/opencode.json`, or the project's):

```json
{ "skills": ["/Users/you/boomi_skills/plugins"] }
```

The Boomi Companion goes where OpenCode reads skills, for example `~/.agents/skills/boomi-integration`. Built from
OpenCode's documentation, not verified on a real OpenCode.

## License

[CC BY-SA 4.0](LICENSE): share and adapt, with credit to Simone Avogadro and under the same license.

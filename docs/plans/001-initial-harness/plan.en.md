# 001: Create forest-harness

Status: 진행 중 (local build done; publishing left)
Korean summary: [plan.ko.md](plan.ko.md)

This file is the source of truth. Keep `plan.ko.md` in sync in the same turn.

## Context
The owner wants one place to define their Claude Code harness (skills, hooks, `CLAUDE.md` rules, document templates) and pull only what a given project needs. The first thing to share is a TODO workflow in which every item gets its own branch and an agent works on it in isolation.

## Decisions
Stated by the user (2026-12-25):
- `forest-harness` is a common folder with its own git repo; it may be public.
- It holds pre-defined harness parts, pulled per project when needed.
- It is tracked separately from any existing project's TODO list.
- Keep Korean + English document pairs.
- One branch per TODO, worked on by agents.

Approved with the plan (2026-12-25; the user fixed the location and asked to go ahead):
- Location: `~/Documents/project2026/forest-harness`.
- After plan approval, agents may commit on that item's `todo/*` branch without asking. Push, PR and merge are not covered.
- Worktrees default to `~/worktrees/<project>/<NNN-slug>/<repo>`, outside iCloud-synced `~/Documents`.
- `TODO/` is never committed to a code repo.
- v1 ships only `todo-flow`. MIT license.

- New skills are written by the user in their own workspace on this repo, so `CLAUDE.md` must be enough to work from (section "Adding a skill or plugin").

## Approaches
| Approach | Trade-off |
|---|---|
| Copy files per project | Simplest; every fix must be repeated everywhere |
| `~/.claude/skills/` | Works at once on this Mac; active in every project, hooks need separate setup |
| **Plugin marketplace repo (proposed)** | Skill + scripts + templates + hooks versioned together, enabled per project; slightly more setup |

## Scope
- In: marketplace skeleton, `todo-flow` plugin (skill, scripts, templates, hook), tests, README, publishing after a separate confirmation.
- Out: adopting it in an existing project, cleaning up existing branches, migrating project-specific skills, other plugins.

## Layout
```
.claude-plugin/marketplace.json
plugins/todo-flow/
  .claude-plugin/plugin.json
  skills/todo/SKILL.md
  skills/todo/templates/           # plan.en.md, plan.ko.md, TODO.md, HISTORY.md, claude-md-rules.md
  skills/todo/scripts/todo.py      # Python 3.9+, stdlib only
  hooks/hooks.json
  hooks/guard_base_branch.py
tests/
docs/plans/
CLAUDE.md  README.md  LICENSE
```
Reference bundled files through `${CLAUDE_PLUGIN_ROOT}` in hooks. Skills use `${CLAUDE_SKILL_DIR}`.

## Design

### Project config: `TODO/config.json`
```json
{
  "project": "my-app",
  "worktreeRoot": "~/worktrees",
  "branchPrefix": "todo/",
  "repos": [
    {
      "name": "api",
      "path": "api",
      "baseBranch": "main",
      "setup": ["npm ci"],
      "verify": ["npm test"]
    }
  ]
}
```
- `path` is relative to the project root (the folder that contains `TODO/`); `"."` for a single-repo project.
- No secrets. `setup` and `verify` run as shell commands, so they are shown to the user at init.

### Index and items
- `TODO.md` lists open items only: 번호 | 제목 | 크기 | 상태 | 저장소 | 브랜치 | 다음 할 일.
- `HISTORY.md` holds one line per completed or cancelled item. Numbers are never reused: next = max over `items/`, `done/`, `HISTORY.md` + 1.
- Statuses: 대기 → 계획 확인 중 → 진행 중 → 확인 대기 → 배포 대기 → 완료; 보류 if paused.
- Sizes: 작음 (both documents, a few lines each), 보통 (full template), 큼 (split into several items).
- Templates gain: size, branch, dependencies, done criteria.

### Skill flow
| Intent | Action |
|---|---|
| init | Detect repos and base branches, propose config, create `TODO/`, show the `CLAUDE.md` rules and add them after approval; add `TODO/` to `.git/info/exclude` when the project root is inside a git work tree |
| add | Allocate a number, add a 대기 row |
| plan | Discuss, write en then ko, set 계획 확인 중, wait for approval |
| start | Requires approval. Fetch, create branch + worktree per repo, run `setup`, dispatch one agent per item, set 진행 중 |
| review | Main session reviews the diff and `verify` output, sets 확인 대기 |
| ship | After the user's check: push, open PR, set 배포 대기. The user merges |
| finish | Confirm the merge and deployment, move to `done/`, add a `HISTORY.md` line, remove the worktree, keep the branch |

- The main session alone edits `TODO.md`. An item's agent edits only that item's documents, by absolute path, because worktrees live elsewhere.
- Agents get the item path, worktree paths, and the project rules in their prompt: a worktree outside the project root does not load the root `CLAUDE.md`.
- Items touching the same files run one after another.
- Multi-repo items use the same branch name in each repo.

### Scripts
- `todo.py` with `init`, `add`, `set`, `start`, `finish`, `cancel`. `start` branches from the freshly fetched `origin/<baseBranch>` and fails clearly when the branch or worktree already exists, or when the item has no repos. A failed `start` undoes what it created.
- `init` detects the base branch (origin/HEAD, `main`, `master`, or the only local branch) and stops when it is unclear; `--base <repo>=<branch>` sets it.
- `set NNN --repo` replaces an item's repos before work starts.
- `finish` works only from 배포 대기 and refuses on uncommitted changes, an unmerged branch or a missing one. Branches are never deleted. An item is finished only after the merge is verified: ancestry, a merged GitHub PR with the same head commit, or the user's confirmation (`--merged-confirmed`) for squash merges.

### Base-branch guard hook
- `PreToolUse` on `Bash`. Blocks `git commit` on a configured base branch and `git push` to it. Handles `git -C <dir>` and a leading `cd <dir> &&`.
- Finds the project by walking up to `TODO/config.json`; inside a worktree, resolve the main checkout via `git rev-parse --git-common-dir`. No config found: allow.
- It prevents accidents and is not a security boundary: indirect commands can bypass it and it does not see the user's own terminal. README recommends GitHub branch protection.

### Coexistence with other workflow plugins
The `CLAUDE.md` rules say that designs and plans go to `TODO/items/NNN-slug/`, and that this approval flow replaces other plugins' document locations and approval steps.

## Steps
- [x] 1. `git init`; marketplace + plugin manifests, `CLAUDE.md`, LICENSE. Check manifest fields against the official docs.
- [x] 2. Templates and `SKILL.md`.
- [x] 3. Scripts, test-first.
- [x] 4. Guard hook, test-first.
- [x] 5. Load the plugin in a throwaway project (`--plugin-dir`) and run the full flow.
- [x] 6. README; scan files for private data (no git history yet).
- [ ] 7. Ask the user, then create the public GitHub repo and push. Requires `gh auth login` (not logged in on 2026-12-25).
- [ ] 8. Register the marketplace on the Mac (local path or GitHub) and install per project.

## Verification
- Unit tests for scripts and hook, using temporary git repos with a local bare remote.
- End to end in a single-repo and a two-repo throwaway project: init → add → plan → start → review → finish. PR creation is checked after step 7.
- Two items in parallel: separate worktrees, no shared changes.
- `finish` stops on uncommitted changes and on an unmerged branch.
- Hook: blocks commit and push on base, allows both on `todo/*`, does nothing without a config.
- A project without the plugin is unaffected.

## Public repo rules
No server addresses, key paths, emails, or details of private projects in files, examples, or commit messages. Check the git author email before the first commit, since it becomes public on push.

## Progress log
- 2026-12-25: plan written. Confirmed locally: Claude Code 2.1.358 has `plugin marketplace add` (path, URL or GitHub repo) and `plugin install`; hooks in an installed plugin use `${CLAUDE_PLUGIN_ROOT}`. No code or git repo created yet.
- 2026-12-25: approved; steps 1-6 built. Deviations: `.git/info/exclude` instead of `.gitignore` (no commit needed on the base branch); numbering moved into `add`; `cancel` added; step 5 used `--plugin-dir` so the user's global plugin settings stayed untouched, so marketplace install itself is untested. Nothing committed yet: the public author email is undecided.

- 2026-12-25: user feedback: never delete risky files without asking. `finish`/`cancel` now stop on git-ignored files, except known regenerable folders, and need `--delete-ignored <repo>:<path>` per file.
- 2026-12-25: user prefers keeping history: `finish`/`cancel` no longer delete branches, only worktrees.
- 2026-12-25: review fixes. Guard: redirects, `if`/`while`, subshell `cd`, heredoc bodies, checkout tracking. Script: `finish` conditions, `set --repo`, `--base`, hidden untracked files, relative worktree root, `start` rollback. Known gap in the guard: `cd $(...) && git commit` is allowed.

## Result
- `python3 -m unittest discover -s tests`: 60 passed on Python 3.11 and 3.9.6.
- `claude plugin validate` on the marketplace and on `todo-flow`: passed; one warning (no `version`, intended).
- Live sessions in a single-repo throwaway project: init, add, plan, start, subagent implementation, review to 확인 대기, local merge, `finish`. All worked; the hook blocked a commit on `main`.
- Two-repo projects and parallel items: covered by script tests only, not by a live session.
- Marketplace install from the local path into an empty project, with a separate Claude config folder: worked. Install from GitHub: not tested.
- Not tested: push + PR creation and `gh` merge detection (`gh` is not logged in).

---
name: todo
description: Manage a project's TODO items from registration to archive - ko/en plan documents, user approval, one git branch and worktree per item, an agent per item, independent review, browser check, PR, cleanup. Use whenever the user wants to register, plan, start, continue, check, ship, finish, pause or cancel a TODO item, asks what is next, names an item number (e.g. "TODO로 등록해줘", "120 계획 세우자", "120 진행해", "120 확인했어", "120 마무리해", "다음 할 일 뭐야"), or wants to set up the TODO workflow in a project ("TODO 초기 설정해줘").
argument-hint: "[번호 또는 할 일]"
---

# TODO flow

Request: $ARGUMENTS

The script does the mechanical steps. NEVER do them by hand (numbers, table rows, status lines, branches, worktrees, archiving):

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/todo.py" [--root <project>] <command>
```
`--help` lists the options. Pass `--root` when the current directory is outside the project, e.g. in a worktree. When the script stops (`중단:`), report the reason. Do not work around it.

## Files
- `TODO/config.json`: worktree location and, per repo, base branch, `copy` (git-ignored files a worktree needs, such as `.env`), `setup` and `verify` commands, `screen` (how to run and open the app, see [screen-check.md](screen-check.md)). No secrets.
- NEVER open or print the files listed in `copy`, in the repo or in a worktree.
- `TODO/TODO.md`: open items only. `TODO/HISTORY.md`: finished and cancelled ones.
- `TODO/items/NNN-slug/plan.en.md`: source of truth, for the AI. `plan.ko.md`: the same decisions and scope, for the user. Update both in the same turn.

## Status
대기 → 계획 확인 중 → 진행 중 → 확인 대기 (user checks the result) → 배포 대기 (merge or production check left) → 완료. 보류 = paused: leave it alone until the user resumes it.

Keep "다음 할 일" accurate with `set NNN --next "..."`. It tells the user whose turn it is.

## Steps

**Set up** (no `TODO/config.json`): find the git repos, then run `init` once with one `--repo` per repo (`init --repo api --repo web`; `init --repo .` for a single-repo project). It prints the base branch it detected for each repo: confirm them with the user and correct `baseBranch` in `config.json` if needed. When it stops because the base is unclear, ask the user and add `--base <repo>=<branch>`. Fill `setup`, `verify` and, for repos with a user interface, `screen` from each repo's own docs and show them to the user, since they run as shell commands. For `copy`, show the names of the git-ignored files (`git status --short --ignored`) and let the user choose, file by file; do not open them. Show `${CLAUDE_SKILL_DIR}/templates/claude-md-rules.md` and add it to the project's `CLAUDE.md` after the user agrees. If a `TODO/` with another format exists, propose a migration first; do not overwrite it.

**Register**: `add --title --slug --size --repo` (one `--repo` per repo). Leave `--repo` out when it is not known yet, and set it before starting with `set NNN --repo <name>`, which replaces the whole list and works only before work starts. Sizes:
- 작음: one obvious change. Keep both documents to a few lines each and delete empty sections.
- 보통: full template.
- 큼: more than one independently shippable result. Propose splitting it into several items.

**Plan**: read the relevant code and settle open questions with the user. Write `plan.en.md`, then `plan.ko.md`. Decide with the user whether a screen changes: `set NNN --screen 있음|없음`. Run `set NNN --status "계획 확인 중"`, summarize, and ask for approval. NEVER edit code before approval. Changing the scope later needs approval again; record it under Decisions, which the reviewer reads.

**Start** (after approval, for this item):
1. Check overlap with items in 진행 중. Items that touch the same files run one after another. An item it depends on must be merged first.
2. `start NNN` creates `todo/NNN-slug` and a worktree in each repo, from the latest base branch. It copies the files listed in `copy` and runs `setup`. It stops for an item without repos, without a screen decision, or with a `copy` file that is missing or not git-ignored. When it fails it undoes what it created; tell the user about anything it lists as left.
3. Dispatch one subagent per item with the prompt below. Different items may run in parallel. For a 작음 item, working in the worktree yourself is fine.

Prompt for the agent (fill in every value; it does not see this conversation):
> Implement TODO NNN. Plan (source of truth): `<absolute path>/plan.en.md`. Work ONLY in these worktrees: `<absolute paths>`. Read each repo's `CLAUDE.md` first. Project rules: `<rules from the root CLAUDE.md that apply>`. Commit in small steps on `todo/NNN-slug`; never push, merge or switch branches. Run: `<verify commands>`. NEVER open or print git-ignored files such as `.env`. Tick Steps, write deviations to Progress log, and commands with actual outcomes to `Checks:` in Result of `plan.en.md`. Leave `Review:` and `Screen check:` empty. Do not edit `TODO.md` or `plan.ko.md`. If the plan is wrong or incomplete, stop and report. Report out-of-scope findings instead of fixing them.

**Review** (after implementation):
1. 작음: read the diff yourself (`git -C <worktree> diff <base>...HEAD`), run `verify`, and fix problems.
2. 보통 and larger: an independent review.
   - `review NNN` runs `verify` and collects the plan, the diff and the results. If a check fails, fix it first.
   - Dispatch a NEW `todo-flow:reviewer` agent. Its prompt is the `Review input` and `Worktree` lines that `review` printed, and nothing else: no summary, no reasons, no hints.
   - Check each finding against the code. Fix the real ones on the item's branch. Then run `review NNN` again, and dispatch another new reviewer if the fixes changed behaviour. At most two rounds; show the user what is still open.
   - Write `Review:` in Result: rounds, what was fixed, what was rejected and why.
   - If the reviewer cannot run, tell the user. NEVER present your own review as the independent one.
3. A changed screen: follow [screen-check.md](screen-check.md) on the final commits.
4. Sync `plan.ko.md`, run `set NNN --status "확인 대기"`, and tell the user what to check and how. The script stops when a step is missing; do the step, never fill in a line for something you did not do. Never report a check you did not run as passing.

**Ship** (after the user has checked the result): push the branch and open a PR in each repo. Link the PRs of a multi-repo item to each other and state the merge order. Run `set NNN --status "배포 대기"`. NEVER merge; the user does.

**Finish** (after the user says it is merged, and deployed if that applies): make sure Result and 결과 are filled, then `finish NNN`. It works only from 배포 대기; NEVER change the status just to get past that. If it cannot confirm a squash or rebase merge, or the branch is already gone, ask the user, and only on their yes pass `--merged-confirmed`. Then propose the next 대기 item without starting it.

**History**: `finish` and `cancel` remove only the worktree. The `todo/NNN-slug` branch, the plan documents in `done/` and the line in `HISTORY.md` stay. NEVER delete a `todo/*` branch, local or remote, unless the user asks for that branch.

**Files that would be lost**: `finish` and `cancel` stop when a worktree holds git-ignored files such as `.env`, local databases or logs. ALWAYS show the user the full list and ask whether to delete, or move each one first. A file from `copy` that still equals its original is removed without asking; one marked `[원본과 다름]` or `[원본 없음]` needs the same yes, and you say which of the two it is without showing contents. Pass `--delete-ignored` only for the paths they said yes to. An earlier "마무리해" is not that yes. NEVER remove a worktree or its files any other way (`rm`, `git worktree remove`, `git clean`).

**Cancel**: confirm with the user, then `cancel NNN`. Unmerged work stays on its branch.

Out-of-scope work found on the way becomes a new 대기 item.

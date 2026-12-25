# CLAUDE.md

Personal Claude Code harness, published as a plugin marketplace. Projects install only the plugins they need. This repo is **public**. Keywords: **MUST** · **NEVER**.

## Layout
| Path | What |
|---|---|
| `.claude-plugin/marketplace.json` | list of installable plugins |
| `plugins/<plugin>/` | one plugin: `.claude-plugin/plugin.json`, plus `skills/`, `hooks/`, `agents/` as needed |
| `tests/` | unittest suites for scripts and hooks |
| `docs/plans/NNN-slug/` | plans for this repo: `plan.en.md` (source of truth) + `plan.ko.md` (for the user). Git-ignored: local only, never committed |

## Adding a skill or plugin
1. Decide where it goes. Same purpose as an existing plugin: add `plugins/<plugin>/skills/<skill>/SKILL.md`. Useful on its own: make a new plugin. Projects switch plugins on and off as a whole, so do not bundle unrelated things.
2. New plugin: create `plugins/<name>/.claude-plugin/plugin.json` and add an entry with the same `name` and `"source": "./plugins/<name>"` to `marketplace.json`.
3. Write `SKILL.md`. `description` decides when it triggers: say what it does and when to use it, with real Korean phrases the user would type. Keep the body short; move long details to files next to it.
4. Put deterministic steps in a script and write its test first. Reference bundled files with `${CLAUDE_SKILL_DIR}` (skills) or `${CLAUDE_PLUGIN_ROOT}` (hooks).
5. Add it to the table in `README.md`, then run the checks below.

A skill that names one project's files belongs in that project, not here. Move it here when a second project needs it, with project-specific values read from that project's config.

## Checks
```bash
python3 -m unittest discover -s tests
claude plugin validate .                    # the only expected warning is the missing version
claude plugin validate plugins/<name>
claude --plugin-dir plugins/<name>          # try it in a session without installing
```

## Rules
- NEVER put server addresses, key paths, emails, tokens or details of private projects in files, examples or commit messages.
- Scripts and hooks: Python 3.9+, stdlib only. macOS ships 3.9.
- Hooks MUST do nothing in projects that are not set up for them, and MUST NOT block work when they fail.
- Leave `version` out of `plugin.json`, so installs from GitHub follow commits.
- Docs are English; `README.md`, `plan.ko.md` and script messages are Korean.
- Commit or push only when the user asks.

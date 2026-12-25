# Screen check

For items with `Screen: yes`. Do it last: after the review fixes, on the final commits. If code changes afterwards, check again.

`screen` in `TODO/config.json`, per repo:
```json
"screen": {"run": "npm run dev", "url": "http://localhost:3000"}
```
`url` may be missing for a repo that only has to run, such as a backend. If a repo of the item needs an entry and has none, find the command in its docs, confirm it with the user, and add it.

1. **Is the address free?** Before starting anything, request each `url`. If something answers, it may be another worktree or the user's own server, and you would be checking the wrong code. Ask the user. NEVER stop a process you did not start.
2. **Start** `run` in the item's worktree of every repo that has it, in the background. Wait until `url` answers. If it does not start, read its output; a missing local file belongs in `copy` in the config.
3. **Open it in a real browser** with whatever browser tool this session has. `curl`, unit tests and reading the code do not count.
4. **Go through "Done when"**: every changed screen and flow, including an empty or error state when the change affects one. Look at the console for new errors. If a login is needed, ask the user to sign in; do not type credentials.
5. **Stop** only the processes you started.
6. **Record** it in Result of `plan.en.md`, and in Korean in 결과 of `plan.ko.md`:
   `- Screen check: <commit>, <url>. <what you did> -> <what you saw>.`

Something looks wrong: fix it, commit, run `review NNN` again for 보통 and larger, and repeat the check.

**Could not check** (no browser tool, the app does not start, address in use): write `- Screen check: not checked - <reason>`. The item stays 진행 중. Tell the user why. Only if they say they will check it themselves, run `set NNN --status "확인 대기" --screen-unchecked`. NEVER describe an unchecked screen as working.

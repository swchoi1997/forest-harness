## TODO workflow
Work is tracked in `TODO/` (never commit it to a code repo). For anything about a TODO item, MUST use the `todo-flow:todo` skill.
- NEVER edit code for an item before the user approves its plan.
- NEVER work on a base branch. Each item has its own `todo/NNN-slug` branch and worktree.
- Approval of a plan allows commits on that item's branch only. Push and open a PR only after the user has checked the result. NEVER merge; the user does.
- Designs and plans go in `TODO/items/NNN-slug/` only. This flow replaces the document locations and approval steps of other workflow plugins.

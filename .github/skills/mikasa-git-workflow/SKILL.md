---
name: mikasa-git-workflow
description: "Isolate MIKASA contributions or integrate reviewed changes"
---

# Isolate MIKASA contributions or integrate reviewed changes

Start with reference/kit/MIKASA.md §18, task scope and repository root.

1. Inspect git status --short --branch and git worktree list. Confirm a base commit with git rev-parse --verify HEAD before linked worktrees.
2. Use disjoint paths on unborn branches. Otherwise isolate conflicting work in a named worktree. Assign one shared writer.
3. Review tracked and new files, git diff --check and staged changes. Run affected tests before scoped commits.

Return path list, base revision, test results and conflicts.

**On failure**

Preserve unrelated changes. Stop on drift. Never force reset, auto-clean or push without approval.

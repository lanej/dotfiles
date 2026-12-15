---
name: worktree
description: Use when isolating coding work, creating agent Git worktrees, or removing completed checkouts with the native worktree manager. Preserve assigned checkouts.
---

# Agent worktrees

Use the native Stagehand CLI for agent-created checkouts. New allocations live at `<primary-repository>/.worktrees/<agent>-<8-hex>/`, before a task name exists. Never fall back to a temporary directory or another allocator when the manager is missing or fails; report the failure and identify dotfiles `make install` as the supported installer.

## Reuse assigned checkouts

Keep explicit user-selected, host-managed and preassigned checkouts, including Codex App, Codex CLI and Claude assignments. Continue there without nesting another checkout or claiming its task/lease ownership. An explicitly requested independent task may allocate from the primary repository.

## Create

Read repository location constraints. The manager resolves the primary checkout even when invoked from a linked worktree, requires the default destination to be ignored, and rejects symlink redirection. Do not pass `--path` to bypass the agent placement convention.

```sh
stagehand start --json
```

Use `stagehand start BRANCH --json` for a fresh descriptive branch. The manager infers the caller and uses local HEAD. For an explicit base or owner, use `stagehand create` with the appropriate flags. Work only at the returned `result.path`. If creation is uncertain, inspect `stagehand status --json` before retrying.

## Finish

Finish only your own allocation once work is committed on a named branch and no other session needs the checkout. From anywhere inside it, run

```sh
stagehand finish
```

From outside, use `stagehand finish PATH` with the returned checkout root. Successful completion removes the checkout and keeps the branch. Return to an existing directory if your shell was inside the checkout. If blocked, preserve the checkout and report the reason. Never follow a failed finish with forced pruning. Reserve prune for separate garbage collection.

# Standalone worktree management

The [Stagehand](https://github.com/lanej/studio/tree/main/stagehand) tool installs the native `worktree` command for fresh task checkouts, global inventory, optional budgets and explicit safe pruning. It has no reusable checkout pool and does not require Python or Go on installed machines. Cleanup uses Bash, Git, `lsof` and standard Unix tools; optional `sqlite3` adds Codex session information.

## Opt in

The `ai` set selects the manager for agent launchers and stops selecting new Treehouse installations. For standalone use, add `worktrees` to this machine's existing set list, then run `make plan` and `make install`:

```toml
sets = ["macos", "worktrees"]
```

The set selects `worktree-manager` and its `lsof` dependency, and disables future installation of the older standalone `worktree-policy` binary. Existing machine sets and explicit overrides still compose normally. You can instead set `worktree-manager = true` in the machine's `[tools]` table.

Ordinary installation builds Stagehand 0.3.0 from the catalog-pinned Studio revision in a temporary directory. `STUDIO_COLLECTION_DIR` explicitly selects an existing checkout instead; an older checkout elsewhere on disk does not block bootstrap. Go is an installation dependency. A selected checkout with a different component version is rejected before replacement. `project-update update studio` builds the selected collection source. For a collection release, set `STUDIO_RELEASE_TAG` to its published tag. `WORKTREE_INSTALL_BINARY` selects an offline native executable with an adjacent `.sha256` file. The installer verifies the executable and checksum, preserves modified or unmanaged binaries, and installs `~/.local/bin/worktree` with a `stagehand` alias.

Configuration selects the new manager as the existing named hooks' provider, without adding a second observer or replacing repository hook files. `git-worktree-policy` forwards its existing command interface to `worktree policy` when that provider is selected. If both tools are selected, the manager takes precedence. Disabling it and running `make configure` restores the older provider when selected; disabling both disables the named hooks. A selected but missing executable still blocks admission and only warns on ordinary checkout.

A missing `$XDG_CONFIG_HOME/worktree-manager/config.json` (default `~/.config/worktree-manager/config.json`) is initially seeded with the existing `easypost-sandbox` recovery-push owner restriction. Existing configuration, including symlinks, is preserved. Edit that machine-local file to change approved owners. The standalone tool otherwise approves no recovery destinations by default.

## Use

```sh
worktree backfill ~/src ~/.files    # Explicitly discover existing worktrees.
worktree start topic
worktree status
worktree finish PATH                # Omit PATH from inside the checkout.
worktree prune --all                # Preview and explain retention reasons.
worktree prune --all --apply        # Recheck and remove eligible preview candidates.
```

Finish removes a clean checkout and preserves its branch. A blocked removal keeps the task protected. Pruning still requires all other safety checks. Limits remain optional and disabled by default; exceeding one never deletes anything. The existing registry, local Git settings and global budgets remain compatible.

New agent instructions and Codex/Claude launchers use the manager. Checkouts live at `<primary>/.worktrees/<agent>-<8-hex>/`; the manager supplies a branch when none is requested. Existing assigned checkouts and Treehouse ownership records retain their original ownership, and pool directories remain protected. Publisher repair repositories remain separate. See the [tool documentation](https://github.com/lanej/studio/blob/main/stagehand/README.md) for the complete lifecycle, cleanup, JSON and recovery contracts.

Agent launchers require `worktree` 0.3.0 or newer and check the selected executable before creating an integration session or attempting allocation. If `codex --worktree` or Claude reports an incompatible manager, run `project-update update studio`, then check `command -v worktree` and `worktree --version` in the launching shell. An older executable earlier in `PATH` must be updated or removed from that position. Configuration alone does not upgrade installed software.

## Verify

`make test-worktree-manager WORKTREE_MANAGER_BINARY=/path/to/worktree-PLATFORM-ARCH GIT_WORKTREE_HOOKS_GIT=/path/to/patched/git` exercises actual installation, provider selection, global vetoes, missing-binary behavior, opt-out and configuration preservation in disposable homes and repositories. Keep the native executable's adjacent checksum file available. The feature workflow builds the pinned Studio Stagehand revision and compiles patched Git from a shallow upstream clone. Use `project-update update studio` to update dotfiles, select the latest stable upstream Git release, build and install it with local patches alongside the pinned manager, and apply Git configuration. See the [local Git build prerequisites](git-worktree-hooks.md#update-and-build-locally).

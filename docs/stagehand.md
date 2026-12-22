# Stagehand

Stagehand manages agent Git worktrees, inventory, admission budgets, and cleanup. The `worktrees` and `ai` sets select it. To select it directly, set `stagehand = true` under `[tools]` in the machine’s dotfiles TOML, then run `make install`.

Dotfiles installs the pinned Studio component through Studio’s checksum-verifying installer and configures patched Git to call `stagehand policy observe`. The command lives at `~/.local/bin/stagehand`. The installer retires a verified managed Work Tree installation, and dotfiles reads old tool selections during migration. Set `stagehand = false` and run `make configure` to disable the configured hooks.

With Stagehand selected, `make configure` enables Codex archive cleanup by default. It seeds `${XDG_CONFIG_HOME:-~/.config}/stagehand/config.json` or fills in a missing `archive_cleanup.enabled` in an existing file. If only the older `worktree-manager/config.json` exists under the same config root, setup updates it in place. Explicit settings, recovery push permissions and linked files stay intact. Set `"archive_cleanup": {"enabled": false}` to opt out or add `"grace_period": "7d"` inside that object to delay eligibility when enabled.

Use `stagehand status` to compare task protection with the recorded Codex owner. An exact archived thread can qualify on the next prune preview. The default 24-hour HEAD age, merge, clean checkout and activity checks still apply. A session title matched by path cannot establish ownership. In particular, [launcher-owned checkouts](agent-worktree-launchers.md) use a separate exit check. Setup does not install the macOS archive listener. If you already run it, the same setting controls automatic cleanup.

```sh
stagehand start feature/example
stagehand policy status --all
stagehand limits --global --max-worktrees 12
stagehand finish PATH
stagehand prune --all
```

Run `stagehand finish` from inside an owned clean checkout to finish it. Add `--apply` to a prune preview to remove eligible checkouts after Stagehand rechecks them. See the [Studio Stagehand guide](https://lanej.io/studio/guides/stagehand/) for command options and lifecycle behavior.

Run `project-update update studio` to refresh the Studio components and the patched Git runtime. See the [local Git build prerequisites](git-worktree-hooks.md#update-and-build-locally).

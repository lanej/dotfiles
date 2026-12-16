# Stagehand

Stagehand manages agent Git worktrees, inventory, admission budgets, and cleanup. The `worktrees` and `ai` sets select it. To select it directly, set `stagehand = true` under `[tools]` in the machine’s dotfiles TOML, then run `make install`.

Dotfiles installs the pinned Studio component through Studio’s checksum-verifying installer and configures patched Git to call `stagehand policy observe`. The command lives at `~/.local/bin/stagehand`. The installer retires a verified managed Work Tree installation, and dotfiles reads old tool selections during migration. Set `stagehand = false` and run `make configure` to disable the configured hooks.

Edit `${XDG_CONFIG_HOME:-~/.config}/stagehand/config.json` for recovery push and archive cleanup settings. Dotfiles seeds this file on a fresh installation. Stagehand reads an existing Work Tree settings file when the Stagehand file is absent. Existing inventory, budgets, and task registrations remain available through Stagehand.

```sh
stagehand start feature/example
stagehand policy status --all
stagehand limits --global --max-worktrees 12
stagehand finish PATH
stagehand prune --all
```

Run `stagehand finish` from inside an owned clean checkout to finish it. Add `--apply` to a prune preview to remove eligible checkouts after Stagehand rechecks them. See the [Studio Stagehand guide](https://lanej.io/studio/guides/stagehand/) for command options and lifecycle behavior.

Run `project-update update studio` to refresh the Studio components and the patched Git runtime. See the [local Git build prerequisites](git-worktree-hooks.md#update-and-build-locally).

# Installation

**Run `make` to install and configure selected tools and run the selected project updates.** It uses this machine's [configuration sets](configuration.md).

## Set up a new machine

Requires Git, Make, and Bash on macOS or Linux. The [one-line quick start](index.mdx#quick-start) clones or reuses `~/.files` and runs the minimal bootstrap. To run each step yourself:

**1. Clone and initialize the native configuration.**

```sh
git clone https://github.com/lanej/dotfiles.git ~/.files
cd ~/.files
make base
```

**2. Choose this machine's tools.** Edit `~/.config/dotfiles/config.toml`; use `workstation` for the broad setup, then add work-context sets or individual overrides as needed:

```toml
sets = ["workstation"]
```

The file respects `XDG_CONFIG_HOME` and `DOTFILES_CONFIG`. `make base` creates it only when missing and selects the native `macos` or `linux` baseline. See [configuration composition](configuration.md) for available sets and override examples. To add Mermaid CLI and its headless browser for Neovim diagrams, set `tools.mermaid = true`.

**3. Bootstrap, preview, and install.**

The default terminal set selects Kitty. When `kitty` is absent from `PATH`, installation skips building the [native hint helper](../kitty/native-hints/README.md), including on SSH hosts. To build the helper, install Kitty 0.50.0 or 0.51.1 separately and make `kitty` available on `PATH`. Set `tools.kitty = false` in the machine configuration to skip its configuration and helper entirely.

```sh
make bootstrap
make plan
make
```

Open a new shell after setup to load the linked shell configuration.

### Studio

`workstation` already includes `studio`. Select `sets = ["studio"]` for the collection and its dependencies, including Neovim. `make install` installs Indie, Producer, Publisher, Copydesk, Stagehand, and OneSheet from the configured checkout, which defaults to `~/src/studio`. `make` also runs the selected project updates. For Studio alone, use `project-update update studio`.

If the installer reports that the checkout's Stagehand is too old for the dotfiles worktree hooks, run `project-update pull studio` to advance the configured checkout before retrying.

A fresh Indie config enables Publisher, Stagehand, OneSheet, and the selected Neovim and Zellij integrations. Existing TOML and JSON settings take precedence. A fresh Publisher install registers its service and Codex hooks and starts the service when a user service manager is available. Use Codex `/hooks` to review new hooks if prompted.

Run `make` from your normal account. The installer reuses suitable tools and prefers user-level installers. It reports when a missing system dependency needs `sudo` and installs the system package separately from the tools and configuration in your home directory.

Atuin sync tries to enable systemd linger as the target user before falling back to `sudo` on the Linux host. This also applies when a Mac configures the Linux host over SSH.

Publisher installation activates the selected source revision and configures its hooks. Replacing a running service uses Project Update's detached checkpoint and recovery workflow for that same revision. A legacy service that cannot confirm a native checkpoint remains running and reports incomplete activation with a recovery run ID; a staged release alone does not count as a successful installation.

Installer command failures report the failing command, exit status, and captured stdout and stderr. Publisher can return activation details on stdout even when stderr is empty.

## Choose a setup command

| Command | Use it to |
| --- | --- |
| `make` / `make sync` | Install and configure selected tools, then run the selected project updates. |
| `make configure` / `make setup` / `make all` | Apply selected configuration without running the tool installers or project updates. |
| `make base` | Initialize missing machine TOML and link the built-in native baseline, without Python. |
| `make shell git` | Link basic shell and Git configuration without Python. |
| `make bootstrap` | Apply the native baseline and install only uv and Python. Ignores machine TOML. |
| `make plan` | Preview the selected tools and configuration before installation. |
| `make install` | Install selected tools and apply their configuration and integrations. Ensures uv and Python are available first. |

`bash bootstrap.sh` and `bash bootstrap.sh install` are the script equivalents of `make bootstrap` and `make install`. If a tool fails, installation continues with independent tools and their configuration. Post-install hooks run after configuration succeeds. Default `make` still runs project updates after a partial install once the shared plan has been validated. It returns failure if either stage is incomplete. Linting and tests run separately with `make lint` and the `test` targets.

Bootstrap and installation show a progress bar in a terminal and plain phase lines in redirected logs. Failed tools and integration hooks show a short excerpt and print the full log path when output is shortened. Authentication prompts and sudo notices stay visible while the command runs. Set `DOTFILES_BOOTSTRAP_VERBOSE=1` to stream all installer output or set `NO_COLOR=1` for a monochrome bar.

![Terminal capture of make install at 1 of 5 phases while installing Zellij and at 5 of 5 phases with the completion message](images/bootstrap-progress.png)

`make lua-check` runs StyLua and Luacheck on every tracked or untracked, non-ignored Lua source file, including Neovim, WezTerm, tests, scripts, fixtures, and generated modules. `make lua-format` applies formatting before analysis. The editor tool set can use an existing LuaRocks installation to install Luacheck into `~/.local`. Homebrew can also provide Luacheck without elevation. Generated data tables retain their generator's layout with StyLua directives; parsing and static analysis still cover those files. The Lua quality workflow runs the same check for Lua changes in pull requests and on `master`.

## Update an existing machine

From the checkout, pull the latest changes and reapply configuration:

```sh
cd ~/.files
git pull --ff-only
make
```

Open a new shell to load shell changes. Run `make plan` followed by `make install` if you also want to install newly selected tools.

## Shell completions

**`recomp` is the completion refresh helper.** Run it in the current Zsh session after installing a supported CLI or adding a completion file:

```sh
recomp
```

It regenerates completions for supported tools on `PATH`, clears stale completion definitions, and reloads completion in the current shell. No shell restart or plugin setup is needed.

| Command | Effect |
| --- | --- |
| `recomp` | Generate completions and reload the current Zsh session. |
| `recomp add <tool>` | Find a generator, register it locally, and load its completion now. |
| `make zsh-completions` | Generate completion files only; open a new shell afterward. |
| `make` / `make configure` | Generate completions as part of configuration when the shell set is selected. |

`make install` and `make zsh-config` also generate completions. Supported tools include fd, uv, Rust, GitHub CLI, Codex, Zellij, and Atuin; [the generator script](../scripts/make/completions.sh) lists every built-in command. Missing tools are skipped. Tools without generators continue using packaged completions or existing shell integrations.

### Register a local tool

Use `recomp add` for a work-only or other locally installed CLI:

```sh
recomp add epf
```

For a new tool, it tries `epf completions zsh`, then `epf completion zsh`. It validates the output before saving the working command and loads the completion in the current shell. Existing local registrations and built-in generators are reused first. Both the target and generator must already be installed.

For a different command or an override, supply the generator explicitly:

```sh
recomp add cargo \
  rustup completions zsh cargo
```

Registrations stay outside the checkout in `~/.config/dotfiles/completions` (or `$XDG_CONFIG_HOME/dotfiles/completions`). Future `make` and `recomp` runs reuse the saved command. Repeating the same registration leaves the file unchanged; an explicit replacement updates that tool's entry without duplicating it. Built-in generators need no extra local entry unless you override them.

Failed validation leaves the registry and last working completion intact. Hand-written completion files and symlinks are preserved. If the registry itself is a symlink, edit it directly so its managed destination stays intact.

<details>
<summary>Edit the local registry manually</summary>

Each non-comment line contains a completion name, a generator command, and its arguments, separated by spaces or tabs. For example:

```text
epf epf completions zsh
```

Local entries override built-ins, and the first entry for a name wins. Run `recomp` after editing. Arguments are literal words: shell quoting, expansions, and pipelines are not evaluated. `recomp add` rejects arguments containing whitespace; put complex commands in an executable wrapper on `PATH` and register that command instead. Missing targets are skipped during normal refresh; registration does not install software.

</details>

<details>
<summary>Completion files, preservation, and older fd versions</summary>

Generated files live at `~/.zsh/completions/_<tool>`. Failed or empty generators report failure and keep the last working file. Hand-written files and symlinks are preserved; move one aside and rerun setup to let dotfiles manage it. Unchanged output preserves the file and cache; changed output invalidates the dump for the next shell. `recomp` also picks up completion files added by hand and ignores insecure completion directories.

Older fd builds without `--gen-completions` use their packaged `_fd` from standard Zsh completion locations or the fd release directory. If neither source is available, setup explains how to install it and preserves the previous file. `make test-zsh-completions` exercises generation and active-shell refresh.

</details>

## Recover an incomplete setup

The configuration checklist shows green `✓` for completed steps and red `✗` with diagnostics for incomplete steps. Independent steps continue after a failure; the command exits nonzero after the full checklist if anything needs attention. Install missing dependencies or fix the reported issue, then rerun the same target. Existing links and user configuration are safe to reuse.

Zsh starts silently during a partial install, keeping the basic prompt, completion, and history available. The custom fzf integration activates in a new shell when both `fzf` and `fd` are installed. Failed integration generators keep working cached hooks. Existing fzf-tab and tmux plugin directories are preserved, including local tmux plugins without Git metadata; failed TPM installation reports an error for manual recovery.

The native platform set is selected automatically; explicitly requesting unsupported platform tools fails before writing configuration.

| Set | Native configuration |
| --- | --- |
| `linux` | X11, Polybar, bspwm/sxhkd/rofi |
| `macos` | Yabai/skhd |

Color is enabled in terminals. Use `NO_COLOR=1` to disable it or `CLICOLOR_FORCE=1` to enable it in captured output. The [setup requirements](setup-requirements.md) record the intended boundaries and acceptance criteria.

Interactive Zsh sessions in a terminal use the native transient prompt by default. In SSH sessions, `username@hostname` appears in its own Powerline segment before the directory; local sessions omit the identity segment. The full hostname (`%M`) is used when the current directory and Git segments also fit the terminal; otherwise the short hostname (`%m`) is used. Resizing updates the choice without changing the directory or Git layout. When available, the `shortpath` helper shortens each parent directory to its shortest unique sibling prefix and keeps the current directory in full. These abbreviations are display labels. Git status loads in the background while the prompt accepts input. The prompt keeps the last result for the same directory while it refreshes. Consecutive scans in that directory start at least one second apart. A Powerline notch marks the start of the branch segment, which includes commits ahead or behind upstream and indicates an in-progress `merge`, `rebase`, `cherry-pick`, `revert`, `am`, or `bisect`. Merge, rebase, and cherry-pick use glyphs when the theme provides them. A separate segment groups conflicts, staged changes, unstaged changes, and untracked files. Git counts show `1K` at 1,000 and `1K+` above that. Accepted commands retain a `$` marker in scrollback. The marker uses the terminal's error color after a failed command. To use Starship when installed, start a shell with `DOTFILES_ZSH_PROMPT=starship zsh`. [Shortpath installation](../tools/shortpath/README.md#install)

<details>
<summary>Check shell startup and measure performance</summary>

`make test-zsh-startup` checks partial-install startup. `make benchmark-zsh-startup` measures the current home's interactive login-shell startup and exit over 30 runs after three warmups. It reports median and p95 wall time for `zsh -d -i -l -c exit`, including process launch and logout, with global rc files skipped. It inherits your `HOME` and `PATH`; run it on your workstation for representative timings. Use `ZSH_BENCHMARK_ARGS='--runs 60 --json'` for more samples and JSON output.

</details>

## AI tool integrations

| Command | Integration |
| --- | --- |
| `make claude-shared` | Link shared `ai/skills` and `ai/agents` into Claude's installed directories, preserving local entries. Included in `make claude`. |
| `make codex` | Expose shared `ai/skills` through `~/.agents/skills/dotfiles`, preserving local Codex skills. |
| `make codex-skills` | Refresh normalized file-linked or lowercase skill entrypoints in `~/.codex/dotfiles-skills`. Missing external sources are reported and skipped. |

`make configure` with the AI bundle (or `make claude`) also removes user-scope Claude Code plugins listed in [`claude/blocked-plugins.json`](../claude/blocked-plugins.json) when the Claude CLI is available. Add a marketplace-qualified ID there to retire a plugin; Superpowers is the initial entry. Already-absent plugins are a no-op. Invalid configuration, inspection, or uninstall failures mark that step incomplete.

## Worktree tracking and resource limits

The [agent worktree launchers](treehouse-launchers.md) use the [worktree manager](worktree-manager.md) for fresh task checkouts with automatic cleanup on clean session exit. The `ai` set selects the manager; the optional `worktrees` bundle installs it for standalone use. Existing Treehouse allocations retain their ownership records and guarded recovery path, and pool directories remain protected.

The optional [worktree policy](git-worktree-policy.md) tracks linked worktrees across registered repositories, including worktrees created outside the agent launchers, and supports independent per-repository and global count and disk budgets. Limits are disabled by default.

The base set installs the [patched Git runtime](git-worktree-hooks.md#install-through-dotfiles) from a pinned platform package. Shared Git configuration enables global tracking and admission hooks without per-repository installation; budgets remain disabled until configured. Stock Git keeps inventory refreshed through `post-checkout`; callers need explicit preflight checks to block creation. Legacy Treehouse leases remain independent of this machine-wide inventory.

## Shared shell history

With the Atuin recipe selected, `make install` configures sharing when an explicit sync host or saved account is available.
Have current dotfiles installed in `~/.files` on the SSH host and authenticate
to any bastion first. Choose another host with
`ATUIN_SYNC_HOST=dev2 make install`.

To configure sharing again without reinstalling other tools:

```sh
make atuin-sync                         # configure sharing with dev
make atuin-sync ATUIN_SYNC_HOST=dev2     # use another SSH alias
```

The target installs matching Atuin clients and a Linux server, starts a private
SSH tunnel, and merges existing history. Reruns reuse the account and encryption
key. Original stores stay intact; recovery details are saved with owner-only
permissions at `~/.local/share/atuin/self-hosted-account.json` on both machines.
A replacement Mac can recover those details over SSH from the configured server.
Unlock your SSH agent and authenticate to any bastion before running the target.

## Machine migration

From the checkout:

```sh
sh transfer.sh
```

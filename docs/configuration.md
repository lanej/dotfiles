# Configuration sets

The full install and configuration stages read the same TOML configuration at `~/.config/dotfiles/config.toml` (or `$XDG_CONFIG_HOME/dotfiles/config.toml`). OS detection selects the `macos` or `linux` baseline; additional tools and work context are explicit, and the hostname has no effect.

The built-in native baseline (`make base`) and basic linking targets such as `make shell git` need only Make, Bash, and standard system utilities. Configuration-driven targets such as `make config` and `make plan` require Python 3.11+. Default `make` can provision that runtime as part of its installation stage before running project updates.

```sh
make base # Initialize the machine TOML with the detected native set.
# Edit the selected sets, then inspect their resolved settings and source files.
make bootstrap
make config
```

For example:

```toml
sets = ["workstation", "easypost"]

# Individual properties override the composed bundles.
[tools]
mermaid = true
neovim = false

[zellij]
source = "release"
```

| Set | Groups |
|---|---|
| `base` | Patched Git with worktree hooks and shared settings; always applied |
| `shell` | Zsh, history, search, navigation, and command-line tools; selected by default |
| `terminal` | Tmux, Zellij, terminal configuration, font, and monitoring; selected by default |
| `editor` | Neovim, formatters, language servers, parser tooling, and [Mermaid rendering](neovim-mermaid.md) |
| `development` | Language runtimes, Rust maintenance, and development cache configuration |
| `ai` | Claude, Codex, worktree manager, and agent status |
| `publisher` | Opt-in Publisher service with Codex tracking and receipt hooks |
| `worktrees` | Standalone worktree manager with task protection, tracking, optional limits, and explicit safe pruning |
| `studio` | Installs Indie, Producer, Publisher, Copydesk with Neovim, Stagehand, and OneSheet from one checkout |
| `rich-preview` | Takumi CLI and native worker, markdown-it and Geist Mono for static document rendering; Poppler for existing PDFs |
| `workstation` | Includes the editor, development, AI, Studio, and rich-preview sets, plus source-code project setup, mail, and Quarto configuration |
| `macos` | Yabai/skhd installation and their configuration |
| `linux` | X11, Polybar, and bspwm configuration for separately installed desktop tools |
| `easypost` | GitHub app access off, EasyPost direnv integration, and Bedrock setup |
| `personal` | GitHub app access on, EasyPost direnv and Bedrock setup off |

Git and the native platform baseline apply first, followed by the default `shell` and `terminal` bundles, then additional selected sets. The `ai` bundle selects the [Stagehand](stagehand.md). Set `tools.git-worktree-hooks = false` to keep standard Git on machines without Studio. Set `tools.wezterm = true` to link the WezTerm configuration for a separately installed copy. A headless host can disable terminal and desktop recipes individually. On Linux, set `tools.x11`, `tools.polybar`, and `tools.bspwm` to `false`, or maintain a private `linux` set. Work context and additional tool bundles are never inferred from the hostname.

When Studio is selected, the collection supplies Publisher and Stagehand and takes precedence over their standalone installers. Use `tools.studio = false` to skip installation and project updates for the collection.

The repository maintains sets in [`config/sets`](../config/sets). Add private sets under `~/.config/dotfiles/sets/`; local files take precedence over repository sets of the same name, except `base`. A set can include other sets with its own `sets = [...]` list. Dependencies apply before the including set, each named set applies once, and later sets override earlier properties. Machine properties apply last, including overrides to native platform tools. The always-applied `base` supplies Git and shared property defaults, followed by the native OS set and the default `shell` and `terminal` sets. An unconfigured `make install` selects those tools; machine properties can disable individual tools.

Opt into Paseo with `project_updates.paseo = true` in machine TOML. It defaults to false and is available through [Project Update](project-updates.md), outside all sets and the bootstrap tool plan. Disabling Paseo keeps any `[projects.paseo]` overrides in the file for a later opt-in. An explicit legacy `tools.paseo` value in machine TOML is accepted during migration. Move that value to the new setting. The current setting takes precedence if both are present.

Each `[tools]` property enables or disables one catalog recipe. Shared tool dependencies are added once and installed first. Explicitly disabling a required dependency, selecting an unsupported platform tool, or naming an unknown property fails before the tool plan runs. `false` skips that recipe; it does not uninstall an existing application or change that application's own package/plugin management. GUI, mail, and Ruby entries retain the existing configuration-only behavior; those applications are installed separately.

[`bootstrap/tools.toml`](../bootstrap/tools.toml) owns bootstrap version policy, dependencies, installers, Make configuration targets, and preparation/post-install hooks. The checked-in [`config/targets.mk`](../config/targets.mk) is generated from that catalog and the built-in native sets, keeping `make base` independent of Python. This first-stage baseline links Git, shell helpers, and native OS configuration without installing software, and does not read machine settings or private sets. Default `make`, `make install`, and `make configure` resolve the full TOML configuration and respect individual overrides, including native platform tool disables. Use `make config` to inspect values and their sources, or `make plan` to inspect the resolved baseline, full tool selection, and execution phases without applying them.

Version policies default to inclusive stable compatibility ranges (for example,
`compatible = [">=1.26.2"]`). Entries are alternatives; comparisons within
one entry are conjunctive. A single minimum also supplies a deterministic
fallback for fresh installs and CI fixtures, without forcing upgrades or
downgrades of compatible machines. Complex ranges may specify
`preferred_version` separately. Shared runtimes use a single minimum so project
requirements may raise it; the initial bootstrap retains compatible Python and
uv. Exact release or revision fields require a field-specific `pin_reasons`
entry explaining the artifact, patched source, or deterministic output
requirement. The catalog validator rejects unexplained pins even on unselected
tools. CI consumes generated per-tool fixture inputs, not another version catalog.


Use `make install DOTFILES_CONFIG=/path/to/machine.toml` or `DOTFILES_CONFIG=/path/to/machine.toml bash bootstrap.sh install` for an alternate configuration. The full stage rejects a missing explicitly selected file. Every catalog tool has a boolean `tools.<name>` property; `codex.github_enabled` controls Codex GitHub access and `zellij.source` selects `"patched"`, `"release"`, or `"main"`.

For a versioned package recipe, the installer first checks the installed version, then prefers a catalog fallback or a custom release or source installer. A catalog entry such as `fallback = { via = "cargo", package = "fd-find" }` supplies that direct install path. npm fallbacks use `~/.local` or the active NVM installation under `~/.nvm` so upgrades replace older NVM launchers. If the direct install fails, the installer can try a sufficiently recent system package. `via` accepts `cargo`, `go`, or `npm`. The optional fallback `package` defaults to the recipe’s package name. Use the crate name for Cargo, the full install path for Go, and the registry package name for npm. Declare `rust`, `go`, or `node` in `requires` so the resolver schedules that runtime first. The fallback uses the recipe’s version and the installer verifies the resulting executable.

For ordinary non-runtime package recipes, use a range-only declaration when a minimum is sufficient:

```toml
[tools.btop]
compatible = [">=1.4.7"]
```

A single inclusive minimum also supplies the deterministic fallback version (here, `1.4.7`). More complex compatible ranges require an explicit preferred installation release:

```toml
[tools.direnv]
version = "2.38.2"
compatible = [">=2.35.0 <2.38.1", ">=2.38.2"]
```

A range contains space-separated numeric comparisons (`<`, `<=`, `=`, `==`, `!=`, `>=`, `>`); every comparison within one range must match, and any range in the array may match. Versions have one to three numeric components (omitted components are zero). The preferred version must satisfy the array. Bootstrap uses it to check existing executables, system package candidates, and the resulting installed executable; without the field, `version` retains minimum-version behavior for ordinary package recipes. Specialized exact-artifact installers and shared runtimes retain their existing contracts. Tool compatibility does not authorize an unverified content-bound approval format.

Tools that need custom download verification, platform-specific steps, or integration use dedicated installers. A versioned package can use an `install_<package>_from_release` or `install_<package>_from_source` adapter in [`bootstrap.sh`](../bootstrap.sh), which can call a script under [`scripts/`](../scripts/). For example, Bun delegates to its runtime installer and Atuin handles archive verification before placing the executable. Each tool’s selection, version, and dependencies stay in the catalog. Exact release and source identities are appropriate for verified artifacts, pinned native builds, and shared CI tool versions; do not use exact compatibility constraints without a known need. Selected tools can raise a declared shared runtime dependency via `runtime_minimums = { go = "1.26.5" }`; these combine with the catalog and installed-project minima before installation.

The initial uv/Python versions, NVM release, Zellij runtime/compiler identities, CMake fallback, and font release are also defined in the catalog. `bootstrap/versions.sh` is a generated, checked-in shell projection for installers that cannot assume Python exists. Regenerate it after changing these settings using `python3 scripts/dotfiles-config.py --format bootstrap-versions > bootstrap/versions.sh`. Configuration tests check the projection for drift. Machine TOML continues to express selection, not version policy. The retired Starship tool no longer installs or initializes; a legacy boolean `tools.starship` is ignored, so existing machine files need not be rewritten.

`native_packages` maps a package manager to the names it installs. For example, Go uses `{ apt-get = ["golang-go"], dnf = ["golang"] }`, with `go` as the default for other managers. Version lookup and installation use the same name. A versioned recipe declares one package per manager, while system recipes such as the build prerequisites can declare a list. Dedicated adapters handle steps such as verifying a Rocky Linux archive or running LuaRocks after installing its prerequisites.

During `make install`, consecutive plain `system` recipes with no prerequisites share a single package-manager invocation for the commands missing from `PATH`. For example, a fresh machine can install Zsh and tmux in one call. The installer verifies that the requested commands are available before moving on. On Linux, the installer reports when it uses `sudo` to install missing system packages. Versioned recipes and system recipes with custom installers or prerequisites run in plan order.

Neovim installs Taplo through Mason and automatically uses the checkout's local [JSON Schema](../config/schema.json) for these settings, private sets, and repository examples. This provides property and value completion, hover documentation, and inline diagnostics for wrong types, unsupported values, and unknown properties. The schema is read locally; its use does not depend on a hosted schema. Set names can reference private files, so missing sets and dependency cycles remain runtime checks. If you select an alternate machine file outside the conventional directory, launch Neovim with the same `DOTFILES_CONFIG` environment variable.

Other Taplo-based editors can associate the same local schema or use a header comment such as `#:schema file:///absolute/path/to/dotfiles/config/schema.json`. The repository's `.taplo.toml` associates its example and set files automatically. The schema and Python-free Make target list are generated from the runtime definitions; `make test-dotfiles-config` checks that neither has drifted. After changing settings, native sets, or the tool catalog, regenerate them with:

```sh
python3 scripts/dotfiles-config.py --format schema > config/schema.json
python3 scripts/dotfiles-config.py --format make-targets > config/targets.mk
```

`make test-dotfiles-config-editor` checks the real Neovim/Taplo editing workflow and requires both tools on `PATH`.

`IS_EASYPOST` and `BOOTSTRAP_MERMAID` are retired. Select `easypost` or `personal` and set `tools.mermaid` directly. Existing installations should select `workstation` and run `make install` for the previous broad installation; the native platform set is automatic. Use `make configure` to reapply the selected configuration without installing tools. Personal machines must explicitly select `personal` to enable GitHub app access. Rerun `make codex-permissions` and reload Codex to apply that access choice. Rerun `make zellij-runtime` to apply a runtime source change, then restart existing Zellij session servers. Set selection does not uninstall previously installed optional tools. For local PR monitoring, see [the opt-in Publisher setup](publisher.md).

`make codex` converts the shared `ai/agents` Markdown files (including
external symlinks) into personal agents in `~/.codex/agents/*.toml`.
Names, descriptions, and instructions are preserved; Claude model aliases and
tool lists are omitted so agents inherit Codex's model and tools. Agents limited
to Read/Glob/Grep receive a read-only sandbox. Local Codex agents are preserved,
including name collisions. Rerun `make codex-agents` after changing agent
sources, then start a new Codex session. Missing external sources are reported
and skipped.

Codex MCP servers are manually curated in `~/.codex/config.toml`. Setup preserves
user removals, disabled servers, and custom settings; it does not import servers
from Claude or its plugins. The old `codex-mcp` target and importer are retired.
See Codex's
[MCP configuration documentation](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).

`make codex` also installs the shared Claude/Codex tmux window-status hooks.
Run `make codex-tmux` for just this integration, then restart Codex and trust
the new handlers with `/hooks`. The shell's `codex` function uses `--no-daemon`
inside tmux so hooks inherit the launching pane. See
[tmux window status](tmux.md#claude-and-codex-window-status) for the states
and event mapping.

### Bootstrap implementation and CI inputs

`bootstrap.sh` remains the executable entrypoint and exposes shared helpers when sourced. It loads version, package, adapter-loading and progress functions from `bootstrap/lib/`. Optional package-specific definitions live in `bootstrap/installers/<tool>.sh` and are loaded only when needed. Generic packages need only a TOML recipe; adapters are reserved for custom version probes, installation or setup. When calling an adapter function directly, source `bootstrap.sh` and call `bootstrap_load_adapter <tool>` first. Self-contained adapters (direnv, Lumis and Rasterminal) can also be sourced directly by feature workflows. Full setup and lint cover every adapter.

Feature workflows that consume one or a few catalog recipes track the generated per-tool inputs under `bootstrap/ci/` rather than the entire catalog. Regenerate this projection after changing the catalog with `python3 scripts/bootstrap-ci-inputs.py`; the configuration suite rejects stale inputs. These files are CI change selectors, not a second source of version policy. The full setup workflow still evaluates the actual TOML and runs the synthetic bootstrap acceptance suite.

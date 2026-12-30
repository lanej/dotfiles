# Update projects through verified activation

[`project-update update --all`](../bin/project-update) activates enabled projects through verified native controls. Zellij builds and session replacement are deferred by default; its result explicitly reports `activation: "deferred"` and `activation_verified: false`. Services and live consumers verify readiness and restoration. Stateless entries verify the installed artifact. Legacy processes without a trustworthy native checkpoint stay intact and return incomplete activation.

Default `make` installs and configures dotfiles, then calls `project-update update --all` from the same checkout. It runs the update even after a partial install if the shared plan was validated. Make prints a human-readable update summary even when output is captured. Use `make PROJECT_UPDATE_FORMAT=json` to capture the full updater result on stdout. Install progress and failures go to stderr. Use `make project-updates` (also `make update-projects`) for project updates alone, or `make update-zellij` to update Zellij for future sessions while preserving running sessions. Make returns failure when installation or project activation is incomplete. Use the CLI directly to distinguish updater exit codes. uv, Python 3.11+, and Git are required. Invoke `./bin/project-update` directly, or run `make shell` to link it from the normal dotfiles checkout.

```sh
project-update status --all --fetch
project-update update --all
project-update verify --all
project-update wait RUN_ID
project-update prune --dry-run
project-update prune
project-update build intent
project-update update zellij --dry-run
```

In a terminal, updates show a color-coded progress bar for each project and an overall milestone count, followed by a summary of completed, deferred, incomplete, and failed work. A blue clock marks work intentionally deferred. An amber exclamation mark flags incomplete work. Bars advance as milestones finish, so a long build can hold at the same position. `project-update wait RUN_ID` shows progress for the existing run. Piped or redirected stdout receives one JSON result array. Use `--format json` to request that output explicitly or `--format human` to keep the readable summary in a log. Set `NO_COLOR=1` for a monochrome terminal display.

![Project Update with an overall milestone bar, concurrent builds, and distinct deferred and incomplete outcomes](images/project-update-terminal.png)

Collection summaries list each component beneath its project, so Studio shows Stagehand, Publisher, Indie, Producer, and Copydesk separately. “Already current” means the selected artifact was verified without replacement. An incomplete Publisher upgrade remains visible alongside components that verified successfully; it does not imply those components failed installation. Counts at the bottom still count projects.

JSON target reports include expected and running artifact identities, native process ownership, readiness, and session restoration. Project and target reasons explain incomplete results. Exit codes are **0** completion of requested activation, **1** operational failure, **2** invalid usage, and **3** incomplete activation. A deliberately deferred Zellij target does not fail a routine update or count as verified. `verify --all` remains strict and read-only. A mismatch or unknown running identity returns 3, including for Zellij.

## Stage first, then checkpoint and restore

`update` pulls shared checkouts once, stages selected builds except deferred Zellij builds under `--all`, and inventories selected targets plus affected consumers before disruption. An explicit `update zellij` or `build zellij` can stage its curated installation without restarting sessions. `restart` uses the selected installations without pulling or rebuilding. Healthy targets running the selected artifact normally avoid replacement; an unready target still requires guarded activation. Explicit Publisher installation requests checkpointed replacement even for an already selected release so it can reapply hook and service configuration. A consumer checkpoints when a prerequisite will change. Failed targets retain their evidence while independent targets continue. Failed prerequisites block dependent activation.

Independent source pulls and eligible builds can overlap in batches of up to one project per available CPU. Use `--jobs N` with `pull`, `build`, or `update` to change the limit. Shared checkouts and linked worktrees stay serialized, as do adapter-defined source pulls and builds that use shared installation state. Activation begins after staging and follows its existing dependency order. The coordinator log points to separate stage logs for concurrent jobs.

The detached coordinator survives loss of the invoking process. It requests native checkpoints bound to verified ownership, process-start identities, native session IDs, and an operation UUID. Each target has at most 60 seconds to confirm a safe checkpoint. Refused or uncertain checkpoints preserve their owners; cancellation never escalates automatically to forced termination. Services activate before consumers. Applications needing restoration through a deferred Zellij session are preserved before checkpointing and report `terminal-session-restart-deferred`.

`--restart-zellij` makes a session-replacement request explicit for `update` or `restart`. The current [adapter](../scripts/zellij-activation.py) reports `zellij-session-restoration-not-supported` and returns 3 before native checkpointing or replacement; automatic layout and per-client input-mode restoration remain unfinished. This option does not bypass missing native capabilities.

If a confirmed checkpoint had no process or sessions, a successful restore of that same empty target can settle the previous update. The updater checks the recorded identities and scheduler state. An attempted restart or an ambiguous restore still requires fresh evidence.

Managed Octo and Router services retire through their native checkpoint owner and normal exit before OS job replacement. Their startup policy must support stopping after successful exit; a legacy or unknown policy refuses checkpointing before draining work. Final verification binds the restored process incarnation as well as its loaded artifact identity.

Native restoration preserves conversation IDs, Pi transcript paths and checkpointed branches, working directories, layouts, and recoverable input. Interrupted or uncertain effects remain recorded and are never replayed automatically. A changed process incarnation, missing session, different selected artifact, or unverified restoration returns 3. There is no cross-project rollback.

The command prints the run UUID and `project-update wait RUN_ID` recovery command. Active and unresolved private operation records live under `${XDG_STATE_HOME:-~/.local/state}/dotfiles/project-update/RUN_ID`, outside target process trees, with owner-only directories and files. `wait` observes the existing operation and returns its recorded result. Later updates reconcile unresolved native requests through read-only inventory; they do not repeat cancellation or launches with uncertain outcomes. A lost original-restore acknowledgement can be reconciled only when no replacement was requested and the exact original incarnation and artifact are healthy, its checkpoint fence is gone, and its sessions and scheduler state are restored. This releases the old operation's recovery block without establishing selected-version completion. Retain recovery records until restoration is verified or the journal proves no native mutation was issued. Settled runs are automatically retired, including already-current runs, refused checkpoints, and build failures without native effects. Their private diagnostic snapshots are kept under `${XDG_CACHE_HOME:-~/.cache}/dotfiles/project-update/history/RUN_ID` for up to seven days and at most ten runs; `wait` reads these cached results until they expire. Each real update or restart also migrates settled legacy records. A live checkpoint must be released before verification or retirement; a refusal must identify the requested target and operation. Active, uncertain, or malformed recovery records are not removed by age, and installed artifact selection receipts stay in the state directory. Retiring an operation does not change the source checkout, installed artifact, or running process.

Run `project-update prune --dry-run` to preview cleanup and `project-update prune` to retire settled legacy records and enforce diagnostic retention without loading the project registry, invoking adapters, or doing a pull, build, or restart. The preview reports planned archives, removals (including cache evictions), and protected records without creating directories or lock files. It is advisory; actual pruning rechecks the journals and locks. Unresolved operations are retained without attempting native reconciliation; malformed records or cleanup failures are preserved and reported with exit code 1. Use `--format human` for a readable report or `--format json` for the object containing `dry_run` and `entries`. No project names or `--all` are needed.

## Registered projects

| Project | Selected source and native activation |
| --- | --- |
| Studio's Publisher component | `~/src/studio/publisher`; frozen dependencies and the revision-specific installer stage an immutable release with `--stage-only`. Its private selection receipt supplies the expected artifact through that release's CLI. Global launchers, hooks, configuration and service definitions promote after the exact native checkpoint. Legacy or incompatible owners remain running. Active effects without a confirmed native checkpoint refuse replacement, and scheduler pause state is restored against the replacement incarnation. |
| `bedrock-router` | `~/src/bedrock-router`; the owner builder embeds an image identity, then the native installer stages with `--no-start --keep-env --preserve-mcp`. Native admission fencing cancels tracked requests, waits for acknowledgement, and records interrupted requests without replay. Replacement requires the exact checkpointed service owner. |
| `intent` | `~/src/intent`; native installation plus platform-specific remote staging. Existing profiles discover local and paired remote brokers, including configured `dev` and `dev2` targets. Native ownership deduplicates aliases and preserves routing IDs, stable socket paths, and existing SSH connections. Unreachable targets remain incomplete independently. |
| `keylease` | `~/src/1password-agent`; native immutable releases and process-bound broker controls. Supported replacement ends the old credential owner and requires fresh approval. Active conversations lacking authoritative admission, input, or checkpoint metadata remain intact. Signing keys and credential values are never written to update records. |
| `studio` | `~/src/studio` supplies Indie with its Pi host, Producer, Publisher, Copydesk, Stagehand, and OneSheet. Environment-provided Bun satisfies the project's minimum and builds a versioned Indie extension bundle with its selected Pi host. Native checkpoint metadata captures the transcript, session, branch, and recoverable draft. Unowned children, queued input, unsafe active tools, admitted asynchronous commands, or background runtime authority lacking native checkpoints refuse cancellation. Managed relaunch verifies the loaded host bytes and bundle. Publisher uses its own guarded activation controls, and Neovim loads Copydesk from the configured collection checkout. |
| `copydesk` | `~/src/copydesk` tracks Copydesk’s own `main` branch. Project Update pulls that checkout and installs the fetched commit through Lazy for new Neovim processes. Initial dotfiles installation still uses the bootstrap pin in `nvim/lazy-lock.json`. Machines with Neovim disabled skip plugin installation. An enabled profile requires Neovim and lazy.nvim. |
| `paseo` | Opt-in [Paseo Tasks](paseo-tasks.md) checkout at `~/src/paseo-tasks`. Builds install the compatible CLI and stage the selected plugin revision with its pinned Pi runtime. Activation of the staged plugin on a running host is an explicit host operation. |
| `zellij` | Dotfiles' curated runtime and compatible plugins. Routine updates defer builds and session replacement while reporting the current session inventory. Explicit installation updates prepare future sessions. Native automatic restoration remains disabled; running sessions stay intact. See [the activation contract](../zellij/ACTIVATION.md). |
| Stagehand within `studio` | Studio supplies Stagehand, and dotfiles builds the selected patched Git runtime. Both selected executables are verified by path, version, and artifact identity. |

Zellij's upstream default branch remains a mirror; the selected curated runtime and compatible pins stay authoritative. Routine updates in a linked Git worktree report Zellij inventory without pulling into that worktree. Explicit building installs selected runtime/helper/plugin/configuration targets without stopping existing servers. The [installer](../scripts/install-zellij) rebuilds the built-in bars with the fullscreen tab glyph and keeps native activation deferred.

Intent and Keylease remain separate installations. Their adapters retain clean-source checks, native build verification, and immutable releases. Profile discovery does not create SSH approval configuration, change authentication, or enable transports. Unsupported legacy brokers and conversations require deliberate owner-specific recovery before a later update can complete.


## Preserve source selection and local work

`pull` clones a missing checkout from the registry’s `repository` URL or local Git path, using the configured `branch` or the remote’s default branch. The `remote` setting names the clone’s remote and defaults to `origin`. With `verify_remote = true`, the fetch URL must match the registered repository before Project Update fetches or fast-forwards an existing checkout. The registry can set `hydrate_checkout = false` for projects such as Copydesk whose initial clone is used for revision selection. This skips workstation source-code guidance hydration for that clone. Existing paths must already be checkout roots and are never replaced. Dangling symlinks in a configured path are rejected before cloning; live symlinks to existing checkout roots remain supported. Failed clones stop that project before build and leave the reserved destination for inspection before retrying. Status, build, restart, verify and dry runs never create checkouts. Standalone built-in projects select `main`. Zellij and Worktree Manager select `master` in the shared dotfiles checkout. Custom entries without a `branch` follow the remote’s default. For an existing checkout, `pull` fetches the selected branch and fast-forwards a checkout already on it. It prefers `upstream` when present, otherwise `origin`, unless the registry selects a remote. Nonconflicting local edits and untracked files survive; conflicting files, unfinished Git operations, topic branches, detached heads, local commits, and diverged history block the pull. The command never stashes, resets, switches branches, or pushes. Native projects may additionally require clean source before installation.

Projects sharing a checkout pull it once per invocation. `pull_sources = true` invokes an adapter's explicit additional source pull afterward; worktree manager uses it to select stable Git. Build and restart do not refresh sources implicitly. Mutations are locked per affected checkout, independently of other Git tools. `status` reports checkout and installation state; upstream information is cached or unknown unless `--fetch` is requested. `--dry-run` prints actions without fetching, locking, building, or restarting.

## Add a native adapter

Projects are part of the dotfiles configuration. The `studio` set registers the collection as one project and `workstation` includes that set alongside Source Code and the other general project updates. The `easypost` set includes Bedrock Router. Run `make config` to see the resolved entries. Add new entries or override individual fields under `[projects.<name>]` in `~/.config/dotfiles/config.toml`. Project Update honors `XDG_CONFIG_HOME` and `DOTFILES_CONFIG` like the rest of dotfiles. If you customized the former `config/project-updates.toml`, move your project additions and overrides into your machine config.

`project-update --config PATH` still accepts a standalone replacement for isolated runs. Paths expand `~` and `{dotfiles}`. Command arguments also expand `{python}` and the configured `{branch}`. A standalone `{path}` argument supplies the resolved checkout path and requires the configured path to be absolute after expansion. The optional `repository` is required to create a missing checkout. Commands execute in the checkout without a shell and receive the action as their final argument. The Studio collection adapter uses the explicit checkout passed by `project-update`. When invoked directly, it uses the registered Studio checkout unless `--source` supplies an absolute path.

```toml
[projects.example]
path = "~/src/example"
repository = "https://github.com/example/example.git"
branch = "main"
command = ["./scripts/project-update"]
lifecycle = "consumer"
depends_on = ["intent"]
version = "1.2.3"
```

Set the optional `version` field to record a semantic release version, including a prerelease or build suffix when needed. `project-update status` reports the declared version and any semantic tags pointing at the checkout commit. Tags can have a leading `v`. Builds continue to use the project’s existing Git source selection.

Adapters implement `build`, `status`, `inventory`, `checkpoint`, `restart`, `restore`, and `verify`. Native activation actions emit the versioned target contract validated by `scripts/project_update_activation.py`, including explicit checkpoint confirmation and restoration dispositions. Establish the owner's authoritative lifecycle contract before adding its adapter. A successful launch request is insufficient evidence of activation. An optional `clean` removes only project-owned build artifacts and never runs automatically; bundled adapters preserve releases, sessions, dependencies, and state.

Terminal projects can set `automatic_restart = false` in the registry. Deferred terminals are inventoried without checkpoint, restart, or restoration requests. The bundled Zellij entry uses this policy; explicit opt-in still requires a supported native restoration contract.

Use `depends_on_if_present` for activation prerequisites supplied by another optional set. Keylease uses this field for Bedrock Router so the workstation and EasyPost sets can be used independently.

Set `parallel_build = true` only when an adapter can build alongside projects in independent checkouts. Shared runtimes or installation paths require coordination. Builds with this field omitted or set to `false` run alone within the update. A replacement command needs its own explicit opt-in.

Run `make test-project-update` for the driver and adapter detector. Native owner detectors separately exercise real checkpoints, cancellation, process guards, and restoration; controlled adapters do not establish workstation or platform acceptance.

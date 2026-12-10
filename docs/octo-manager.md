# Publisher

Use the `publisher` set or `tools.publisher = true` for new machine configurations. The `octo-manager` set, tool override, and Make targets remain migration aliases. Existing project update keys, checkout paths, service IDs, and data paths retain their old names. New source checkouts use the Publisher repository. A clean cached revision from the former repository URL can still be reused. The installer and publication hook use the same Publisher journals and coordinator as existing installations. The optional publication hook invokes the installed compatibility launcher to avoid selecting an unrelated executable named `publisher`.

Publisher publishes caller-written GitHub PRs through local format validation and a durable pending receipt, without requiring the daemon. Its optional daemon monitors enrolled PRs and returns actionable checks and review feedback to the owning session. Install it explicitly before using [repository-selected PR publication](octo-pr-submission.md). Neither the default configuration nor the `ai` and `workstation` sets enable Publisher's local service or native hooks; configuration does not install software automatically.

## Enable

The optional [shared Beads service](beads.md) provides a separate local work-graph endpoint. It does not replace Publisher's issue lifecycle or dispatch; installing it alone does not connect Publisher to Beads.

Add the switch to the existing `[tools]` section of your machine configuration (`~/.config/dotfiles/config.toml`, or the selected `DOTFILES_CONFIG`):

```toml
[tools]
publisher = true
```

Alternatively, add `"publisher"` to your existing `sets` array. Then inspect and install:

```sh
make plan
make install
```

The managed installer supports macOS and Linux on x64 and arm64. The recipe installs its declared Git, GitHub CLI, Go and Bun dependencies, checks out the exact Publisher revision pinned in `bootstrap/tools.toml`, and delegates release installation, service startup and Codex hook configuration to Publisher's own installer. Publisher uses shared Bun on PATH and declares its minimum in `package.json`; successful installation contributes that minimum to the [shared runtime requirements](setup-requirements.md#project-runtime-requirements). Dotfiles retains a qualifying installed Bun and prefers the system package manager when an upgrade is needed. Its shared release fallback verifies SHA-256 checksums and supports Linux musl. Modified cached checkouts and conflicting installation locks fail without being replaced. When a running owner requires a checkpoint, the installer records its staged receipt and uses the detached Project Update coordinator to activate that exact revision, including reapplying hooks on reinstall. Legacy owners without native checkpoint controls remain running and return incomplete activation (3), with the reason and recovery run in the installer output.

`make configure` applies configuration without installing or starting Publisher. The install stage uses the pinned revision and reuses existing releases while reapplying the native hook and service configuration. With `workstation` selected, default `make` also runs Project Update for Publisher, which can advance its checkout and activate a new release through its native lifecycle controls. The explicit `pull-latest` target is available for managing Publisher directly.

## Manage Publisher directly

Run these targets from `~/.files`. They require Python 3.11+; installation also requires Git, GitHub CLI, Go, and download access. They operate on Publisher without installing the rest of the selected tool plan.

| Target | Behavior |
| --- | --- |
| `make publisher-install` | Install the catalog-pinned release, configure native hooks, and start its service. |
| `make publisher-reinstall` | Reapply the currently installed revision and its hook/service configuration. |
| `make publisher-pull-latest` | Resolve upstream `main` to one exact commit, then install and start that revision. `publisher-pull` is an alias. |
| `make publisher-start` | Enable and start the installed service; leave an already running process in place. |
| `make publisher-restart` | Enable and restart the installed service, or start it if it is stopped. |

Reinstall reuses the existing versioned release and retained state; it does not force a rebuild or delete cached artifacts. Service controls use launchd on macOS and the user systemd manager on Linux, require an installed service definition, and propagate manager failures. The dashboard remains a separate client: attach with `publisher dashboard`.

## Hooks and runtime

Use a Codex host exposing its app-server control socket and authenticate GitHub through the existing `gh` CLI. Publisher uses that socket to deliver into the session. Installation can prepare hooks before Codex is running, but it cannot establish delivery until that host is available.

| Native hook | Purpose |
| --- | --- |
| `SessionStart` | Register the owning session and recover applicable unread messages. |
| `UserPromptSubmit` | Record exact incoming message/digest receipts and recover unread messages. |
| `PostToolUse` | Enroll successfully attached GitHub PR artifacts for background monitoring. |

If Codex requests trust approval, review the three Publisher definitions in its `/hooks` flow. Installing JSON is distinct from the host accepting and executing hooks; dotfiles does not bypass that trust decision. Unrelated hook commands, custom settings and curated MCP configuration are preserved. Create PRs through [the required Publisher submission command](octo-pr-submission.md); the separate interception hook is installed only through `make codex-octo-hook` and still requires native host trust. Private and public tracking use existing GitHub permissions, without repository allowlists.

`make codex-permissions` installs scoped command allowances in `$CODEX_HOME/rules/octo-manager.rules` (default `~/.codex/rules/octo-manager.rules`). They cover inspection, local PR validation, delivery receipts, acknowledgments, and caller activity reporting through `publisher` and the home-directory launcher. Legacy launcher allowances remain available for saved receipts. The grouped allowances include issue, assessment, history, repair-list, and conflict inspection. `read ID` retrieves evidence and records delivery; it does not accept, resolve, or merge work. Both `merge ID` and `messages merge ID`, publication, issue approvals and lifecycle changes, assessment retries, rebase requests, and service controls receive no allowance from this policy. Setup replaces only its marked block and preserves other rules and unrelated Codex settings. It neither installs nor starts Publisher, grants hook trust, nor broadens filesystem or network access for other commands. Restart Codex to load newly installed rules. Legacy `pr ID`, `action ID`, and bare `activity` calls remain outside the allowance because their prefixes overlap newer command groups; use grouped inspection commands when supported.

macOS uses launchd; Linux uses `octo-manager.service` under the selected configuration home’s `systemd/user` directory. If a user manager is unavailable, installation still provides the launcher and hooks, reports `started: false`, and prints a foreground command with the same installation environment. A detected manager’s configuration or startup failure is an error.

The launcher is `~/.local/bin/publisher`, state is `~/.local/state/octo-manager`, installed releases are under `~/.local/share/octo-manager/releases`, and the macOS service is `com.lanej.octo-manager`. Hook/config installation backups remain under Publisher's state directory. Platform-specific source/dependencies live under `$XDG_CACHE_HOME/dotfiles/octo-manager` (default `~/.cache/dotfiles/octo-manager`). An existing different-owner PR remains assigned to that owner.

Persist the default worker model in `workerModel` under `~/.config/octo-manager/config.json`; `serve --model` overrides it. These settings survive reinstalling Publisher. Provider-qualified selections such as `amazon-bedrock/us.anthropic.claude-sonnet-5-5` use native Bedrock authentication without copying credentials or requiring a Codex login. Supply the service's existing AWS environment separately; on Linux, keep custom environment setup in a user-owned systemd drop-in so regeneration of the managed unit preserves it.

```sh
publisher pr list --json
publisher agent inbox --agent-id AGENT_ID --applicable-only
```

Publishing with a known Codex thread enrolls the PR by default. Use `--no-track` to opt out. The attachment hook enrolls existing PRs attached to the session. For an existing PR that was published without enrollment or never attached, use `publisher pr track --url URL --thread-id THREAD_ID`. Receipt means the host received context; it does not accept or resolve actions or authorize repairs or merges.

## Disable future installation

Set `tools.publisher = false` or remove the optional set. This prevents future installation; it does not uninstall an existing release or stop its service. Stop a running macOS service with `launchctl bootout gui/$(id -u)/com.lanej.octo-manager`, or a Linux service with `systemctl --user disable --now octo-manager.service`. Remove only the three Publisher commands from the configured Codex hooks file when retiring that integration; preserve unrelated commands and retained Publisher state.

## Repository notification policy

When the source-code project profile selects Publisher, setup seeds `octo-manager.toml` without overwriting an existing file. Its state-specific instructions refer to installed project guidance. `merging.auto_merge = "project_stage"` follows the effective stage in `.source-code.json`: research and alpha enable inherited auto-merge; beta, production, and unknown stages disable it. Literal `true` or `false` selects a repository-wide default. Per-PR `--on` and `--off` override inheritance; `pr auto-merge PR --inherit --agent-id AGENT` resumes it. Promotion updates inherited PRs and invalidates readiness when the effective switch changes.

The coordinator reloads local policy on its scheduler cadence without GitHub requests. Enrollment binds a verified checkout to the PR’s repository. Invalid or unavailable policy suspends inherited automatic merging and retains last-valid instructions; explicit switches and already-submitted operations retain their separate authority and reconciliation. Authored policy is preserved by source-code upgrades, and shadow setup excludes the seeded file locally.

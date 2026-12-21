# Zellij maintenance reference

This repository-only guide covers installation, implementation boundaries, and verification. Daily usage lives in the [Zellij overview](zellij.md), [keybinding map](zellij-keybinds.mdx), and feature guides under `docs/zellij/`. This document is not published by the documentation website.

## Runtime and configuration

The selected runtime recipe is defined in [the tool catalog](../bootstrap/tools.toml); its patched revision and native build settings live in [the runtime installer](../scripts/install-zellij). The patched runtime carries the CLI completion, shutdown flush, initial-client registration, concurrent permission-cache, and nested-session cycle fixes needed by the supported workflows. Upstream release and main selections do not imply those fixes are present.

Patched builds use Rust 1.95.0 and cache artifacts under `${XDG_CACHE_HOME:-$HOME/.cache}/dotfiles/zellij/target/<revision>-<patch-digest>`. The installer reuses a verified runtime when the revision, patch, toolchain and host match. Changing compiler settings alone leaves it installed.

New builds default to ThinLTO and 16 codegen units so the last crate can use multiple cores. Cargo chooses the job count. Set `CARGO_BUILD_JOBS=2` on a memory-constrained host. To favor a smaller executable on the next build, set `CARGO_PROFILE_RELEASE_LTO=true` and `CARGO_PROFILE_RELEASE_CODEGEN_UNITS=1`. Use `DOTFILES_BOOTSTRAP_VERBOSE=1 make` to see compiler progress during setup.

```sh
make config
make zellij-runtime zellij
make zellij-status zellij
```

Runtime installation and configuration are separate operations. Configuration alone does not compile or provision software. Without a compatible runtime and built status artifact, `make zellij` selects the legacy configuration. A prebuilt bar can be supplied with `ZELLIJ_STATUS_WASM=/absolute/path/lane-status.wasm`.

Restart existing session servers after changing the runtime or loaded plugins. Replacing an executable or WASM file does not update a running instance. Keep `$HOME/.local/bin` ahead of package-manager binaries. Preserve malformed permission caches for diagnosis rather than replacing them silently.

`make zellij`, `project-update build zellij`, and `project-update update zellij` preapprove the permissions requested by the managed status, pane-navigation, command-prompt (including its palette), and copy-hop plugins for future sessions. Built-in plugins receive their permissions from Zellij. The pinned runtime preserves the full cached grant when one plugin role requests a subset. The installer preserves other grants, shares the runtime's permission-cache lock, and reports malformed or unsupported cache content without replacing it. Routine `--all` updates defer the Zellij build, and existing sessions retain the [project-update activation policy](project-updates.md). A dialog already pending in an old server is not dismissed by editing the cache; the new grants apply when the plugin requests permissions again.

## Native host helpers

All Zellij runtime helpers live in the [native Rust CLI](../zellij/cli/src/main.rs). Existing `bin/zellij-*` commands and Claude/Codex title hooks link directly to `zellij/target/release/lane-zellij`, which selects the command from its invocation name. This preserves the caller environment without starting a shell. The [file-hint adapter](../bin/zellij-image-hints) invokes the installed native helper without rebuilding. It fails with an actionable installation error when the helper is absent. Its historical command name remains compatible with existing Zellij bindings. `zssh` delegates to `zellij-helper ssh`, and Zsh retains only hook/widget registration and shell-local editor state.

Full `make install` builds the helper when Zellij is selected, including the legacy release. Build explicitly with `make zellij-helpers` after pulling an update if not running full installation. The [build script](../scripts/build-zellij-helpers.sh) records its start time so source edits during compilation remain detectable. Configuration-only commands and minimal bootstrap only create links. The Kitty file shortcut never runs Cargo or silently executes an absent helper; it reports how to install it. The tool installers, configuration provisioning, test harnesses, and Neovim/Zsh integration glue retain their host languages; interactive operations need no Python interpreter or `jq`.

For Kitty file hints, the launcher executes the installed native helper immediately. Kitty uses the ticket and pane geometry handshake when the native helper is ready. The `dotfiles-hints-v2` handshake enables file routing; an older `dotfiles-hints` receiver receives only image selections. `dotfiles-hints-error` stops the picker and leaves an interactive missing-helper error open until Enter. Sessions without the launcher retain the ordinary five-second fallback to native Kitty hyperlinks.

The [routing table](../zellij/file-routes.toml) is installed on the Zellij host, where files are resolved and programs run. Neovim registers its socket, process, and pane identity in a private `lane-zellij-editors-<uid>` directory under `$XDG_RUNTIME_DIR`, or the host temporary directory when unset. Entries belong to one server lifetime and are checked against the live editor before reuse. Normal editor exit removes its entry; stale entries are ignored. See [file opening and routing](keybindings.md#open-a-file-from-a-zellij-pane) for setup and extension rules.

| Rust module | Responsibility |
| --- | --- |
| [session](../zellij/cli/src/session.rs), [agent](../zellij/cli/src/agent.rs) | Attach, SSH, shared popup, shutdown confirmation, forwarded-agent recovery |
| [context](../zellij/cli/src/context.rs), [panes](../zellij/cli/src/panes.rs), [navigation](../zellij/cli/src/navigation.rs) | Session inspection, shared pane views and captures, nearest multiplexer, and client-aware pane navigation |
| [titles](../zellij/cli/src/titles.rs), [auto_title](../zellij/cli/src/auto_title.rs), [agent_titles](../zellij/cli/src/agent_titles.rs) | Shared ownership records, shell titles, Claude/Codex lifecycle titles |
| [picker](../zellij/cli/src/picker.rs), [preview](../zellij/cli/src/preview.rs) | Tab/session/client choices, pane moves, swaps, safe viewport previews |
| [image_hints](../zellij/cli/src/image_hints.rs), [file_routes](../zellij/cli/src/file_routes.rs), [editor](../zellij/cli/src/editor.rs) | Kitty file selections, host-side extension routing, and Neovim registration and reuse |
| [balance](../zellij/cli/src/balance.rs) | Bounded native boundary resizing and layout revalidation |
| [clipboard](../zellij/cli/src/clipboard.rs), [notify](../zellij/cli/src/notify.rs) | Private copy buffers and bounded notification history |
| [components/picker](../zellij/cli/src/components/picker.rs) | Embedded Skim selection, shared theme roles, adaptive preview placement and typed candidate return; callers own matching text, preview policy and actions |
| [status](../zellij/cli/src/status.rs), [protocol](../zellij/protocol/src/lib.rs) | Status/config/reload commands and shared host/plugin contracts |

Notification and title files retain their existing formats. Automatic title ownership still includes the live socket incarnation. Notification writes, title updates and pane balancing use file locks released by the OS when a process exits; replacing a helper does not transfer ownership to a new server lifetime. Pane transfers and resizes remain single-shot, with inspection after mutations and no retry on uncertain results.

`zellij-context inspect` reports panes, tabs, clients, and verified caller context; `--json` preserves the native metadata with `available`, `selection_required`, or `unavailable` status. It never selects a session automatically from the session list. `zellij-pane open`, `image`, and `capture` accept explicit session and target IDs, validate the current server identity, and preserve focus. Open/image return a verified pane ID and keep an interactive shell after completion so the installed navigation plugin can leave the view. Image uses an installed `kitten` or `kitty` with streaming transfer and does not install a viewer. Capture preserves raw terminal text and optional ANSI/scrollback; it does not capture pixels. Queries and mutations are sequential observations, not an atomic session snapshot.

## Feature ownership

The [status plugin](../zellij/status/src/main.rs) renders the top bar, observes native attention, and coordinates client-specific helpers. Its background receiver routes paste and attention bindings to the invoking client. The [navigation plugin](../zellij/navigation/README.md) owns bare pane-navigation keys. The [command-prompt plugin](../zellij/command-prompt/README.md) owns private prompt, command-history, and new-session routing.

Status helpers use the pinned runtime's existing-only pipe delivery. A missing status instance is an error, rather than a request to launch a floating plugin pane. Delivery remains limited to matching status instances, so an unrelated permission prompt cannot delay it. Paste and attention shortcuts remain inert until their background receiver installs client-specific bindings. Notification sends require acknowledgement of their request ID; an older server or plugin that cannot confirm delivery reports failure rather than silent success.

Native Zellij owns current attention, including detached sessions. The [notification helper](../bin/zellij-notify) combines a snapshot of pending attention with bounded history. Previews validate the live server before and after viewport capture. Recorded notices also validate the originating pane process. History stores event text and can miss intermediate transitions while every source client is detached.

The [clipboard helper](../bin/zellij-clipboard) keeps the Neovim session buffer separate from terminal clipboard writes. OSC 52 copying has no terminal acceptance acknowledgement. Local buffer checks do not establish acceptance by a particular terminal or SSH transport.

The [picker](../bin/zellij-picker) preserves live panes when moving or swapping. These operations are sequential, not atomic. Their stale-client checks do not make concurrent moves transactional; partial changes require inspection rather than automatic rollback. The [balance helper](../bin/zellij-balance) uses native resize steps rather than loading replacement layouts that could create new shells.

## Forwarded-agent and session safety

Remote programs share `~/.ssh/dotfiles-agent/forwarded.sock`, a per-user link inside an owner-only directory. Each fresh forwarded SSH login atomically selects its owned raw socket. Mux children only select the stable path, so stale inherited sockets cannot roll back a newer login. Session names, server identity, and popup ownership do not affect the selection. The latest forwarded login serves every session on the host.

The SSH login hook updates the link before launching programs, without running a command inside Zellij or discovering a server through parent processes. Missing or invalid incoming sockets fail visibly and leave the selected agent unchanged. No private key material is copied.

Shutdown validates the owning Unix socket again before ending a session. The client-detach chooser uses fresh attachment identities and receiver ownership, rejecting observed stale selections rather than falling back to detaching every other viewer.

Nested viewers cannot switch into a containing session, including through the native session manager or `--close-current`. The runtime rejects the switch before detaching or scheduling closure. Ancestry follows committed renames and includes all attached containing viewers; detached viewers cannot recreate an old ancestry through a late reply.

Recursive direct attachments exit with an error and clear their nested guest state. The host session remains available, and panes opened with `--close-on-exit` close when the rejected client exits.

## Verification

Choose checks for the affected feature, following [the verification guide](verification.md). The existing entrypoints include:

```sh
zellij setup --check
make test-zellij-helpers
make test-zellij-pane
make test-zellij
make test-zellij-notifications
make test-zellij-notifications-ui
make test-zellij-status
make test-zellij-codex-titles
make test-zellij-claude-titles
make test-zellij-navigation
make test-zellij-layout
make test-zellij-session-cycles
make test-zellij-sessions
make test-zellij-auto-title
make test-zellij-tab-labels
make test-zellij-command-prompt
make test-zellij-session-keys
```

`make test-zellij-helpers` runs Rust formatting, Clippy with warnings denied, unit tests, and native CLI checks with controlled external-command responses. These validate command contracts and file behavior without claiming a live Zellij integration.

`make test-zellij-session-cycles` checks recursive switches, renames, and direct attachment against the installed runtime without building helpers or plugins. It also runs as part of `make test-zellij-sessions`.

The real-terminal detectors install into private temporary homes and sessions. They exercise configured prefix keys, preserve process and scrollback identity, and clean up only their own sessions. Some checks require Neovim, fzf, Rust, or installed navigation artifacts. Runtime installation has its own cache and upstream-download boundary; orchestration tests do not establish live release availability.

Run `make test-ssh-agent` for local-agent preservation, shell startup, direct attachment, and invalid-source checks and `python3 scripts/test-zellij-agent-update.py` for pinned-runtime reconnects, popup survival, and unsafe-source rejection. These use real temporary agents but do not open a real SSH connection or authenticate against 1Password.

The notification detector validates fixed-width wide and narrow layouts and colored source previews. A previous live-resize check disrupted input; whether that came from the runtime or the test harness remains unresolved. Do not treat fixed-width checks as proof of live-resize behavior.

Agent lifecycle fixtures verify configured title updates, ownership, and restoration without running a live Claude or Codex model task. Likewise, mock/native buffer checks do not establish system-clipboard acceptance in a user's terminal.

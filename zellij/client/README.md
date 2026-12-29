# zellij-client

This synchronous Rust crate targets the pinned Zellij fork on Unix. It has no dependency on the dotfiles CLI or its session index. Run `cargo test --locked --manifest-path zellij/Cargo.toml -p zellij-client` from the repository root.

`current_socket()` checks that the absolute path in `ZELLIJ_SOCKET_PATH` names an owned Unix socket whose basename equals `ZELLIJ_SESSION_ID`. It returns `None` only when both variables are absent. Use it for the calling pane. Resolve explicit session names independently to avoid routing cross-session actions to the caller.

`Client` exposes pane-relative focus, terminal focus, session switching, renaming, floating pane visibility, writing, pane creation, screen capture and pane, tab and client queries. `Placement` keeps split direction, target tab, proximity and focus policy with the caller. Pane and tab queries return JSON text.

`Client::request(action, query)` sends a generated `contract::action::ActionType` directly to a resolved Unix socket and returns the original `ServerToClientMsg`. Supply a terminal ID when the action needs pane context and a shared absolute deadline for the operation. Queries wait for `Log`, `LogError`, or `Exit`; mutations can also complete with `UnblockInputThread`. `output` extracts text or reports the server's error. Each request owns its connection; failed or uncertain requests are never replayed. Frames are limited to 4 MiB.

`Client::pipe(CliPipeAction)` sends one explicit payload and collects output for its routing ID until the matching pipe-release message. An empty `pipe_id` gets a unique routing ID. `PipeResponse` retains the output and original completion (including exit code); `into_output` reports nonzero exits or server errors. Aggregate output is limited to 4 MiB. It does not read stdin, send an EOF payload, or replay requests; socket loss before release leaves the outcome unknown.

Status requests use the pinned runtime's `existing-plugin:<URL>` target, equivalent to `zellij pipe --existing-plugin URL`. It preserves configuration matching and delivery to every attached clone while refusing to launch a missing plugin. A broadcast would also wait for unrelated plugins with unanswered permission requests; an ordinary URL target could create a floating status pane.

## Dotfiles integration

Named session discovery and capability policy belong to callers. Automatic titles resolve `zellij-context title-context` once when installing the shell hooks, then pass the resulting JSON in `ZELLIJ_TITLE_CONTEXT`. The helper checks the session index and socket incarnation before reading panes and before renaming. A replaced server invalidates the cached context; start a new shell or source the title hook again. Existing automatic-title records retain their identity and title format.

Session discovery uses the pinned runtime's `directories` 6 platform paths and `contract_version_1` namespace directly, including the socket-directory hash used for an overridden ZELLIJ_SOCKET_DIR. It launches no runtime subprocess; each named lookup resolves the session name through the read-only index and checks the owned Unix socket's identity.

`contract.rs` is the complete, unmodified prost-generated contract from the runtime revision in `scripts/install-zellij`: [upstream source](https://github.com/lanej/zellij/tree/6fbfb412738221f97748bf8a06a27abc8de70516/zellij-utils/assets/prost_ipc). It uses the runtime's prost 0.12 series. Refresh or verify it with `python3 scripts/sync-zellij-contract.py` or its `--check` option; compilation needs no protobuf compiler or runtime source checkout.

The Lua codec and contract generation live in [zellij-client.nvim](https://github.com/lanej/zellij-client.nvim). Neovim consumes a pinned library revision; this repository retains session discovery and navigation policy.


The live navigation suite counts Zellij subprocesses for navigation, context inspection and capture in CI. To compare release builds locally, set `ZELLIJ_BENCH_BASE` to an absolute path to a pre-migration `lane-zellij` binary and run `make test-zellij-navigation`. The suite measures 30 alternating samples per binary after two warmups. Navigation runs against the left edge of a single pane to keep focus constant. Times include helper startup and the multiplexer ancestry check where applicable. The regression gate enforces zero Zellij subprocesses for these operations. Navigation must also launch zero `ps` processes. Zsh checks ownership at binding time. Timings are diagnostic.

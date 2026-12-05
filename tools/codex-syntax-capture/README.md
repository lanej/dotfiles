# Codex native syntax capture

This small executable calls Codex TUI's production code-block highlighter without
starting an agent session. It captures the native component, not a full CLI screen.
The shared syntax audit uses the resulting ANSI rows to inspect its existing
semantic cases.

```sh
cargo build --locked --manifest-path tools/codex-syntax-capture/Cargo.toml
tools/codex-syntax-capture/target/debug/codex-syntax-capture \
  --source design-system/fixtures/data/service.json \
  --language json \
  --theme design-system/generated/sage-midnight.tmTheme \
  --width 112
```

The binary emits one JSON object with `schema: 1`, `mode: native-component`,
`component: codex-tui`, `surface: codeblock`, the requested language and width,
source and theme digests, the native theme name, engine versions, pinned upstream
source identity, and `ansi_rows`. It never wraps or truncates source lines. An
insufficient width, invalid theme, or terminal control characters fail before
capture evidence is emitted. Unknown languages preserve Codex's native plain-text
fallback so that the audit can detect missing highlighting.

## Native boundary

`vendor/highlight.rs`, `vendor/highlight_streaming.rs`, and `vendor/color.rs` are
byte-identical upstream files. `upstream.json` pins their commit and SHA-256 hashes;
the build rejects changed source. The direct highlighting dependencies match that
release's lockfile, and this package's lockfile preserves the resolved dependency
versions.

The executable places the supplied theme in a temporary native `themes` directory,
then invokes `set_theme_override` and `highlight_code_to_lines`. Codex owns language
alias resolution, its two-face grammar bundle, theme selection, highlighting,
fallbacks, and conversion into Ratatui styles. The adapter only serializes those
styles into ANSI. In particular, Codex retains bold and foregrounds while omitting
italic, underline, and theme backgrounds; the terminal owns the canvas background.

Adaptive terminal-theme selection and bundled model-theme lookup belong outside
this capture boundary. Their adapters panic if reached, preventing an unexpected
fallback from being mistaken for the requested custom theme. No model request,
authentication, app-server process, or live user configuration is used.

Run the native controls with:

```sh
cargo test --locked --manifest-path tools/codex-syntax-capture/Cargo.toml --test capture
```

## Updating the pin

Update the sources from one immutable `openai/codex` release commit, preserving
their bytes and accompanying license/notice. Update `upstream.json`, the relevant
dependency versions from that commit's `codex-rs/Cargo.lock`, and this package's
lockfile together. The audit checks the Codex release against the installation pin
and reassesses exact-version limitations when it changes.

Review native captures and the source diff when updating; replacing the production
module with a separate Syntect implementation would stop testing Codex behavior.
Upstream's Apache-2.0 license and notice are preserved in `vendor/LICENSE` and
`vendor/NOTICE`.

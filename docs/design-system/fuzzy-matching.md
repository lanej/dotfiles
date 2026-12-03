# Fuzzy matching

The shared `match` role gives matched characters the same foreground on selected and unselected results wherever the native application exposes that control. Sage resolves it to dusty pink (`#D89DAE`). Nord keeps its existing `status.success` alias (`#A3BE8C`); the shared default remains unchanged. Selection backgrounds, ordinary result text, pointers, multi-selection markers, and diagnostic status have separate roles. Bold or underline can add emphasis without changing the match color.

Matching and ranking remain native to each tool. A shared color does not make different engines choose the same results or matched character positions. An empty query adds no match emphasis.

## Sources and generated adapters

Edit [shared role defaults](../../design-system/tokens.toml), [preset roles](../../design-system/themes/), or the [shared picker styles](../../design-system/adapters/fuzzy.toml), then run `make theme-generate`. The adapter owns role selection and emphasis; the generator owns native color syntax. Picker code loads the generated output. Do not copy palette values into individual launchers.

| Location | Purpose |
| --- | --- |
| `design-system/tokens.toml` and `design-system/themes/*.toml` | Declare `match`, selection, text, and status roles; choose preset values. |
| `design-system/adapters/fuzzy.toml` | Compose shared result, match, selection, query, pointer, and metadata styles. |
| `scripts/theme.py` | Translate roles into version-specific native color options. |
| `design-system/generated/fzf.txt` | A `--color=...` argument for fzf, including `hl` and `hl+` mapped to `match`. |
| `design-system/generated/skim.txt` | A `--color=...` argument for standalone Skim 0.16.0, matching the tool-catalog pin. |
| `design-system/generated/skim-5.txt` | The raw color value for embedded Skim 5.9.0, matching the Rust lockfile. |
| `design-system/generated/shell.sh` | Export fzf and standalone Skim colors through `FZF_DEFAULT_OPTS` and `SKIM_DEFAULT_OPTIONS`. |
| `design-system/generated/colors.json` | Pass resolved roles to owned consumers, including the Go directory picker. |
| `design-system/adapters/neovim.toml` | Map FzfLua and Blink highlight groups; generation emits `neovim.lua`. |
| `design-system/adapters/atuin.toml` | Preserve Atuin's supported semantic and syntax foregrounds. |
| `design-system/integrations.toml` | Record native ownership, reload behavior, and customization limits. |

The two Skim outputs are deliberate: the installed `sk` binary and embedded library expose different color-option vocabularies. Both use `matched` and `current_match` for the shared match foreground, with explicit normal and selected match backgrounds. Standalone 0.16.0 names ordinary text `fg`/`bg`; embedded 5.9.0 requires `normal`/`normal_bg` and supports additional attributes and fields. The older parser does not support per-color bold modifiers. Changing a version pin requires checking its adapter and native fixture together; fixture installers read the standalone Skim and Atuin pins from the tool catalog.

## Active consumers

The shell loads `shell.sh` after application defaults. `bin/dotfiles-fzf` reads `fzf.txt` for callers outside that shell setup. Rust fzf subprocesses use the central utility in `zellij/cli/src/util.rs`; the shared component in `zellij/cli/src/components/picker.rs` loads the embedded Skim output. Both paths honor `DOTFILES_THEME_DIR` for isolated generated themes. Individual pickers still own their candidates, previews, and actions.

The [directory and worktree picker](../directory-picker.md) uses the native Go/Charmed renderer in `tools/directory-picker/view.go`. Its launcher passes the generated `colors.json` roles through the existing JSON configuration. Matched runes use `match` plus underline, preserving the row's selection background and `NO_COLOR` behavior. When the native binary is absent, the launcher uses fzf with `fzf.txt` and adds only underline attributes to `hl` and `hl+`; that fallback retains the shared match foreground.

Neovim maps `FzfLuaFzfMatch` and `BlinkCmpLabelMatch` to `match`. [The FzfLua configuration](../../nvim/lua/fzfconfig.lua) keeps generated colors enabled for the highlights, command-history, and search-history providers, which otherwise supply their own match colors. It disables Tree-sitter overlays in the result window with `winopts.treesitter.enabled = false`: those decorations can replace fzf's match foreground, including matches inside quoted strings. Preview syntax highlighting remains enabled. Selection keeps its native highlight background.

Blink has a shared highlight mapping; the fuzzy comparison profile does not capture a completion menu. Telescope is disabled in `nvim/init.lua`; its retained compatibility groups do not make it an active integration.

Regenerate colors and open a new picker to apply changes. Existing shells need to source the regenerated `shell.sh`; Neovim can reload with `:colorscheme dotfiles`. Changes to the Rust component require rebuilding and installing the CLI. Explicit caller color arguments and later environment options can override the generated defaults.

## Native exceptions

### Atuin

The [tool catalog](../../bootstrap/tools.toml) pins Atuin **18.21.0**. Its [theme API](https://github.com/atuinsh/atuin/blob/v18.21.0/crates/atuin-client/src/theme.rs) accepts foreground color strings for a fixed set of meanings. It exposes no independent match, selected-text, or selection-background role. The [history renderer](https://github.com/atuinsh/atuin/blob/v18.21.0/crates/atuin/src/command/client/search/history_list.rs) chooses these styles:

| History text outside Vim normal mode | Native style |
| --- | --- |
| Selected, matched character | `AlertWarn` foreground, bold |
| Selected, unmatched character | `AlertError` foreground, bold |
| Unselected, matched character | Its syntax or `Base` foreground, bold |
| Unselected, unmatched character | Its syntax or `Base` style |
| Selection indicator | Default terminal style |

`Important` styles active tabs in the [interactive search UI](https://github.com/atuinsh/atuin/blob/v18.21.0/crates/atuin/src/command/client/search/interactive.rs); it does not control history matches. Vim normal mode reverses selected cells through a separate native path.

The adapter therefore keeps `AlertWarn = "status.warning"` and `AlertError = "status.error"`. Reassigning those meanings would alter real warnings or failed-command metadata and would still leave unselected match foregrounds unchanged. Atuin is a documented exception to pink-match parity. Independent styling needs a native API/renderer change; this integration uses the official release installer without a local Atuin patch.

### Zellij command prompt

The native command prompt is separate from the CLI's Skim pickers. Its [completion renderer](../../zellij/command-prompt/src/palette.rs) underlines matched grapheme clusters while retaining native text colors and the selection background. This path currently has no independent match-foreground mapping. See the [command-prompt guide](../../zellij/command-prompt/README.md) for its interaction behavior.

## Native review

The `fuzzy` profile in [the native review contract](../../design-system/native-review-contract.toml) compares the same candidate list, nonempty query, and terminal geometry across `fuzzy-fzf`, `fuzzy-sk`, `fuzzy-embedded`, `fuzzy-neovim`, and `fuzzy-atuin`. Each also has an `-empty` case using a query with no results. The [shared fixture](../../design-system/fixtures/fuzzy-picker.toml) includes ordinary commands, a match inside a quoted string, Unicode before a match, and a long candidate so a color check can also expose syntax-color overrides, shifted highlighting, or truncation mistakes.

The first four surfaces check the shared foreground on selected and unselected matches. Atuin checks its documented native styles and status colors. Its history database is disposable; the fixture does not read or sync personal history. Run the profile against generated Sage and Nord output. The runner requires the pinned binaries and locked Neovim plugins; the embedded surface also needs the compiled Rust picker fixture.

```sh
DOTFILES_THEME_DIR=/path/to/generated-theme \
THEME_SKIM_FIXTURE_BIN=/path/to/lane_zellij-test \
  uv run --script scripts/test-theme-native.py --profile fuzzy \
  --plugins-dir /path/to/theme-tools/plugins --review-dir /tmp/fuzzy-review
```

The Charmed directory picker retains its separate [native workflow check](../../scripts/test-directory-picker-native.py). That fixture checks the exact `/pmt` matched glyphs and shared foreground on a selected worktree and an unselected directory alongside its existing filtering, resize, and shell-navigation assertions.

Native captures and per-character checks establish rendered behavior. Generated-file checks alone establish mappings and wiring. Review outputs remain unapproved evidence until their native frames and assertions have been inspected; a configured role or an inactive compatibility group is not a successful interactive check.

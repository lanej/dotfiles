# Fuzzy matching

Fuzzy pickers preserve useful syntax and semantic styling while making matches visible on selected and unselected results. Match emphasis and row selection are separate. Plain results use the shared `match` foreground; results with syntax can use matched-character underlines while retaining syntax colors. The selection background and pointer identify the current result.

The `match` foreground is dusty pink (`#D89DAE`). Some syntax overlays paint a foreground after the matcher has rendered. Those results keep their syntax and use an independent match attribute instead of discarding syntax to force every match pink. Native tools with fewer style controls retain the explicit exceptions below. Status, pointers, and multi-selection markers keep separate roles; there is no promise that every matched character has the same color across every native surface.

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

The two Skim outputs are deliberate: the installed `sk` binary and embedded library expose different color-option vocabularies. Both use `matched` and `current_match` for the shared match foreground, with explicit normal and selected match backgrounds. Standalone 0.16.0 names ordinary text `fg`/`bg`; embedded 5.9.0 requires `normal`/`normal_bg` and supports additional attributes and fields. The older parser does not support per-color bold modifiers. Changing a version pin requires checking its adapter and native fixture together; fixture installers read the standalone Skim, Atuin, and ripgrep pins from the tool catalog.

## Active consumers

The shell loads `shell.sh` after application defaults. `bin/dotfiles-fzf` reads `fzf.txt` for callers outside that shell setup. Rust fzf subprocesses use the central utility in `zellij/cli/src/util.rs`; the shared component in `zellij/cli/src/components/picker.rs` loads the embedded Skim output. Both paths honor `DOTFILES_THEME_DIR` for isolated generated themes. Individual pickers still own their candidates, previews, and actions.

The fzf shortcuts loaded by `sh/alias` read the active generated theme when opened. If the theme file is missing, `dotfiles-fzf` uses the shell’s exported palette or fzf’s own defaults. Preview text and backgrounds come from the shared `preview` component. Borders and labels use the picker border and heading roles. The shell pickers call `bin/dotfiles-preview`. Its `path` mode shows a shallow directory tree, a type label for binary files, or up to 200 lines from the first 64 KiB of a text file. The `selection` mode used by `f` also accepts arbitrary piped text. Its `source` mode gives Ctrl-T a full, unnumbered text file and Ctrl-R a Zsh-highlighted history entry. Both file views delegate syntax highlighting to `dotfiles-view`. Set `NO_COLOR` to a nonempty value for plain preview output in every mode.

The process picker keeps PID, owner, and command together so similar invocations can be compared and filtered by account. The prompt names the action on the selected rows. Each preview identifies the focused process and its owner, then shows the information needed for that action. Long lists can share a wide screen with the preview. On narrow screens the panes stack. When only a few matches remain, the preview starts directly below the last result. This ordering follows ViewRule’s [decision-centered information pattern](https://github.com/lanej/viewrule/blob/aff4400feed8cfd4e52ce76eeea459044c1f6661/plugins/claude-code/guide/v1/decision-context.md).

| Shortcut | First evidence in the preview | Action on Enter |
| --- | --- | --- |
| `fkill [signal]` | Process tree for the focused PID | Send the displayed signal to each selected PID. The default is `SIGKILL`. |
| `fpstree` | Process tree for the focused PID | Print the tree for each selected PID. |
| `flsof` | File paths and socket endpoints with their descriptors and types | Print the full `lsof` listing for the selected PIDs. |
| `fps [query]` | State, CPU, memory, elapsed time, and parent PID | Print the original `ps auxww` rows for the selection. |

The `process` preview accepts `--view tree`, `--view files`, or `--view summary` and a PID. It keeps the full invocation available with the primary evidence. Executable names use the theme’s function color when they can be verified. File paths and socket endpoints use the regular text color. Descriptors and types use muted text. Tab marks multiple rows and Ctrl-R refreshes the list.

Only positive numeric PIDs reach process actions. Cancelling the selector returns its cancellation status without running an action. Process and file previews report unavailable data when a process exits, access is restricted, or the optional inspection command is missing.

The prompt names the action, and each selector shows the fields needed to distinguish candidates. Repository destinations and branch names use text or heading colors. In Sage Midnight, dusty rose identifies the characters that matched the query.

| Shortcut | What you compare in the selector | What the preview adds |
| --- | --- | --- |
| `git bp` | Local branch, current branch marker, tip subject | Comparison base, file and line counts, and patch |
| `gwt [query]`, `zw` | Worktree path, repository, branch, current checkout, lock state | Staged, unstaged, and untracked files, branch changes, and recent commits before jumping to the checkout |
| `git bpr` | Unmerged remote branch and tip subject | Comparison base, file and line counts, and patch before tracking the branch |
| `git sa` | Unstaged tracked paths and change kinds | Working-tree patch for the focused path before staging the selection |
| `git sl` | Short commit hash, subject, refs | Author, date, change summary, and patch |
| `prco` | PR number, draft status, title, author | Source and target branches, state, description excerpt |
| `gh-clone`, `phab-clone` | Repository name and description, plus language or status | Local clone destination, existing directory, and available repository metadata. Alt-R requests the README. |
| `op_items`, `op_password` | Item title, vault, category | Tags, last update, item ID. Item reads only occur after acceptance. |
| `f` | Input path or piped text | Directory contents, file source, or the literal text being selected |

Git previews use a single file heading and hunk location. Short panes put added and removed line counts directly above the patch. Taller panes also list affected paths. `dotfiles-diff --preview` uses the generated Lumis theme and hides the line-number gutters. Source syntax, additions, and deletions retain their own roles. Repository and vault metadata use the full width below the results. Related fields share a line where they fit, and labels wrap with their values.

Shell bindings use the same action vocabulary. File and directory insertion, changing directory, recalling a command to edit, and completing an argument each have a distinct prompt. The fzf history preview starts hidden. When Atuin is active, Ctrl-R opens Atuin’s history search. The shared preview window adjusts its placement when the terminal resizes.

The [directory and worktree picker](../directory-picker.md) uses the native Go/Charmed renderer in `tools/directory-picker/view.go`. Its launcher passes the generated `colors.json` roles through the existing JSON configuration. Matched runes use `match` plus underline, preserving the row's selection background and `NO_COLOR` behavior. When the native binary is absent, the launcher uses fzf with `fzf.txt` and adds only underline attributes to `hl` and `hl+`; that fallback retains the shared match foreground.

Neovim maps `FzfLuaFzfMatch` and `BlinkCmpLabelMatch` to `match`. [The FzfLua configuration](../../nvim/lua/fzfconfig.lua) retains Tree-sitter syntax in result windows and leaves preview syntax enabled. For Tree-sitter results, native fzf `hl` and `hl+` attributes underline matches on selected and unselected rows. The syntax decoration owns the foreground; the underline remains the match signal. Providers without Tree-sitter retain the shared match foreground. This uses the native match positions without adding a second matcher.

The highlights, command-history, and search-history providers keep generated fzf colors enabled instead of supplying their own inverse match colors. Source providers such as buffer lines and grep use their real buffer/file metadata for syntax. When ripgrep is available, the configuration also enables native result syntax for `live_grep`. Its ripgrep options clear the usual match color with `match:none`, then add `match:style:underline`, preserving regex-match emphasis under the syntax layer. Those positions come from ripgrep; fuzzy-match underlines come from fzf. Selection retains its native background independently of either matcher.

Blink has a shared highlight mapping; the fuzzy comparison profile does not capture a completion menu. Telescope is disabled in `nvim/lua/dotfiles/plugins/navigation.lua`; its retained compatibility groups do not make it an active integration.

Regenerate colors and open a new picker to apply changes. Existing shells need to source the regenerated `shell.sh`; Neovim can reload with `:colorscheme dotfiles`. Changes to the Rust component require rebuilding and installing the CLI. Explicit caller color arguments and later environment options can override the generated defaults.

## Syntax sources and extension boundaries

Syntax needs a declared source type. A buffer's filetype, a source file, or an explicit shell-history provider supplies one. A generic clipboard string or directory label does not. Keep unmatched syntax and semantic colors intact, and check match emphasis and selection backgrounds separately when extending a renderer.

| Active path | Available source information | Current syntax behavior and extension boundary |
| --- | --- | --- |
| FzfLua buffer lines, grep/live grep, and source-location providers | Buffer filetype or source path and line | Native result syntax uses that metadata; matches remain underlined. Live grep requires ripgrep; all source syntax requires its grammar. |
| Shell fzf command history | The configured shell-history provider is Zsh | `dotfiles-preview source --language zsh` reads the history entry from standard input. Inline syntax would need to preserve history identity, query matching, and selection output. |
| Shell file pickers and completion | The selected filesystem path | `dotfiles-preview path` delegates source highlighting to `dotfiles-view`. Result labels remain paths, not source-code snippets. |
| Standalone Skim | Caller-provided standard input | The shared adapter supplies colors. A caller must provide real source metadata or preformatted content before adding syntax. |
| Embedded Skim clipboard history | Stored strings, without language or source-file metadata | Results and previews remain text. Do not assign a grammar by guessing what a copied string resembles. A future source-aware caller can supply a typed display separately from its selectable identity. |
| Go/Charmed directory picker | Paths, branches, status, agent labels, and a selected README file | Result fields retain their semantic roles outside matches. README previews use Glow for Markdown and wrapped text as a fallback. These fields are not treated as code; a future code-result provider would need source metadata. |

The [shell setup](../../zsh/fzf-options.zsh), [clipboard item](../../zellij/cli/src/clipboard.rs), and [directory preview renderer](../../scripts/directory_preview.py) define these boundaries. A colored preview does not establish syntax highlighting in the searchable result list.

For a producer that already supplies ANSI syntax spans, [fzf 0.59's native color composition](https://github.com/junegunn/fzf/blob/v0.59.0/src/result.go) can preserve surrounding syntax while applying `hl`/`hl+` to the actual matched positions. A `match` foreground replaces the syntax foreground on those matched characters; attribute-only `hl:-1:underline,hl+:-1:underline` retains their original foreground instead. This is a supported path for typed ANSI producers, not an automatic language classifier. Neovim's later Tree-sitter decorations are a separate rendering layer, which is why those providers use underlines.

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

The `fuzzy` profile in [the native review contract](../../design-system/native-review-contract.toml) compares the same candidates, nonempty query, and terminal geometry across `fuzzy-fzf`, `fuzzy-sk`, `fuzzy-embedded`, `fuzzy-atuin`, and three actual Neovim providers: `fuzzy-neovim` (command history), `fuzzy-neovim-blines` (buffer lines), and `fuzzy-neovim-grep` (live grep). Each also has an `-empty` case using a query with no results. The [shared fixture](../../design-system/fixtures/fuzzy-picker.toml) includes ordinary commands, a match inside a quoted string, Unicode before a match, and a long candidate so a color check can also expose syntax-color overrides, shifted highlighting, or truncation mistakes.

The plain fzf and both Skim surfaces check the shared foreground on selected and unselected matches. Neovim checks syntax foregrounds, match underlines, and selection backgrounds; buffer lines and live grep use an isolated Bash source file and the locked parser. Atuin checks its documented native styles and status colors using disposable history. Run the profile against generated Sage Midnight output. The runner requires the pinned binaries, including ripgrep, locked Neovim plugins and grammars, and the compiled Rust picker fixture.

```sh
DOTFILES_THEME_DIR=/path/to/generated-theme \
THEME_SKIM_FIXTURE_BIN=/path/to/lane_zellij-test \
  uv run --script scripts/test-theme-native.py --profile fuzzy \
  --plugins-dir /path/to/theme-tools/plugins \
  --treesitter-site /path/to/theme-nvim-tools/site --review-dir /tmp/fuzzy-review
```

The Charmed directory picker retains its separate [native workflow check](../../scripts/test-directory-picker-native.py). That fixture checks the exact `/pmt` matched glyphs and shared foreground on a selected worktree and an unselected directory alongside its existing filtering, resize, and shell-navigation assertions.

Native captures and per-character checks establish rendered behavior. Generated-file checks alone establish mappings and wiring. Review outputs remain unapproved evidence until their native frames and assertions have been inspected; a configured role or an inactive compatibility group is not a successful interactive check.

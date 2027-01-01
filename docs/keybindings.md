# Keybinding registry

The registry owns the focused image viewer bindings, all 32 configured Kitty shortcuts and all 26 active skhd window shortcuts, and checks them against any new native bindings. Both configurations generate their owned shortcuts from `config/keybindings.toml`. Initial coverage is explicit root-mode mappings in `kitty/kittyconf` and default-mode hotkeys in `yabai/skhdrc`. A shortcut free in Kitty can still be consumed globally by skhd: Cmd+Shift+L, for example, is bound there to move a window east.

```sh
make keybindings
uv run --no-project scripts/keybindings.py list --chord cmd+shift+l
uv run --no-project scripts/keybindings.py list --chord cmd+shift+l --json
make check-keybindings
```

Reports identify both actions and their source locations. Modifier order and aliases such as `super`/`cmd`, `opt`/`alt`, and `return`/`enter` normalize to the same chord. A `global-overlap` means skhd may intercept a Kitty shortcut; a `duplicate` means two bindings claim the same chord within an application. These are conflicts to inspect, even when an override was intentional. The tool does not automatically change keys or decide whether skhd is running.

The inventory also checks explicit bindings in the modern, legacy, and standalone popup Zellij configs. Each file has its own keymap. Two Zellij bindings conflict when their keys normalize to the same value and their modes overlap. Uppercase `P` and `Shift p` are equivalent. For `Ctrl-f P`, query `list --chord shift+p` and look in the Zellij `tmux` mode, which `Ctrl-f` enters.

Coverage excludes includes, application defaults, macOS system shortcuts, tmux, Neovim, Zellij runtime overrides, and live runtime state. An empty query means there is no matching binding in the scanned sources. Unsupported syntax in a scanned binding produces an error.

## Own a binding

To backfill from existing native configuration, extract unmanaged bindings as TOML records:

```sh
uv run --no-project scripts/keybindings.py extract skhd > /tmp/skhd-bindings.toml
uv run --no-project scripts/keybindings.py extract kitty > /tmp/kitty-bindings.toml
```

Extraction reads only the selected native source file and works before a registry or generated markers exist. It prints registry table fragments, with original source locations as comments, but does not modify files. Review the suggested chord-based IDs and placeholder descriptions, give them descriptive names, and append the records to `config/keybindings.toml` under its existing version header. Remove the corresponding native mappings and add the generated marker pair before generation. Duplicate chords or unsupported syntax fail without partial TOML output. Bindings already in a generated section are excluded, so extraction after a complete backfill produces no records. Commented-out examples are not imported.

Edit [the registry](../config/keybindings.toml) for an owned shortcut:

```toml
[[binding]]
id = "kitty.open-last-web-link"
app = "kitty"
chord = "cmd+shift+o"
action = "kitten open_last_url.py"
description = "Open the last web link."
```

IDs must be unique. `app` is `kitty` or `skhd`; actions remain native configuration strings, owned by their application. Chords accept letters, digits, F1–F20, Enter, Tab, Space, Backspace, Escape, Delete, Home, End, Page Up/Down, Insert, and arrow keys with explicit Ctrl/Alt/Shift/Cmd modifiers. Kitty also supports Equal and Minus. Unknown names, skhd punctuation, hardware keycodes, side-specific modifiers, and layout-dependent shifted-symbol equivalence are outside this adapter. Supported names follow [Kitty's key aliases](https://github.com/kovidgoyal/kitty/blob/master/kitty/key_names.py) and [skhd's literal names](https://github.com/koekeishiya/skhd/blob/master/src/tokenize.h); generation translates canonical Enter and Page Up/Down back to the application's spelling. A record has exactly one chord and one action. Give multiple shortcuts separate IDs. Registry records describe intended configuration; native parsers remain authoritative for action validity.

Actions preserve native backslash-newline continuations and tabs, including indentation inside quoted shell arguments. The TOML export encodes them with string escapes; generation restores them without flattening commands. Other fields remain single-line strings, and bare action newlines or other control characters are rejected.

Run `make generate-keybindings`, inspect the diff, then run `make test-keybindings` and the affected application's native check. For link shortcuts, run `make test-kitty-last-url`. Commit the registry and its generated output together. The CI check rejects conflicts and stale generated content.

Generation changes only the section between `# BEGIN generated keybindings (scripts/keybindings.py)` and `# END generated keybindings` in each source file. Everything outside that section remains native configuration. To migrate an existing binding, add its registry record, remove its unmanaged mapping, and place one marker pair where its generated section belongs. Preserve mapping order when application override rules matter. A missing or malformed marker pair is an error; the tool does not append or relocate sections automatically.

```sh
uv run --no-project scripts/keybindings.py generate --check
make generate-keybindings
```

Generation refuses detected conflicts before writing. It does not reload applications or change installed symlinks. `list` and `check` combine desired registry records with unmanaged source bindings, excluding the generated section to avoid counting owned entries twice. When the generated section differs, `drift` names the affected file; repair it before relying on installed behavior. Owned records point to the TOML declaration, and unmanaged bindings point to their native file and line.

The CLI exits 0 for a successful inventory or clean check, 1 for check conflicts/drift, and 2 for invalid input or I/O errors. `generate --check` exits 1 on drift without writing; generation conflicts exit 2. JSON reports contain `coverage`, `bindings`, `conflicts`, and `drift`. `--root` before the subcommand inspects a different checkout.

## Close Kitty windows and tabs

| Shortcut | Action |
|---|---|
| Cmd+Q | Close the active Kitty window with confirmation. |
| Cmd+Shift+D | Close the active Kitty window with confirmation. |
| Ctrl+Shift+W | Close the active Kitty window with confirmation. |
| Cmd+W | Close the active tab with confirmation; Enter defaults to No. |

A Kitty window is a terminal pane within a tab. Cmd+Q is mapped to close that window rather than quit the entire application. Closing the last window also quits Kitty on macOS.

`confirm_os_window_close 0` disables the global close guard, allowing OS-window closes and application quit requests during system restarts to proceed without a Kitty prompt. Cmd+W uses `close_tab_with_confirmation.py` to always ask before closing the tab, including at an idle shell prompt. Press **Y** to close or **N**, **Escape**, or **Enter** to keep the tab. The other three shortcuts use `close_window_with_confirmation` and also ask before closing. Reload configuration with **Cmd+Shift+R** after changing this setting.

## Open a file from a Zellij pane

Focus the agent pane containing the filename and press **Cmd+Shift+U**. Pick a home-row hint to open the file. Text opens in an existing Neovim in the same Zellij tab, with keyboard focus moving to the editor. If several registered editors exist, choose one with the keyboard; Escape cancels. If none exists, Neovim opens in a split on the right. Unsaved buffers are preserved.

References such as `src/main.rs:42:7` open at line 42, column 7. Absolute paths, `~/` paths, quoted paths with spaces, and `file://` hyperlinks work too. File-link fragments accept `#42`, `#L42`, `#L42C7`, and line ranges such as `#L42-L50`, which open at their first line. Common extensionless names such as `README` and `Makefile` are recognized.

Images open in a preview split on the right. The preview starts centered and shrinks large images to fit. Focus the preview and press **f** to fill the available space while preserving aspect ratio, **+** or **=** to zoom in, **-** to zoom out, and **hjkl** to pan. **1** shows actual pixels and **0** or **r** restores the initial view. Press **c** to copy the absolute image path to the system clipboard, **o** to open its containing folder, or **Shift+O** to open the image in the default app. All three preserve the current view. Linux uses `wl-copy` on Wayland or `xclip` on X11, and `xdg-open` for files and folders. Manual zoom holds its scale on resize. Opening or reloading an image resets the view. Press **q**, **Escape**, or **Enter** to close it. From a floating source pane, a new editor or preview opens in another floating pane. The same picker opens ordinary hyperlinks with Kitty.

Edit `[image_view]` in [config/keybindings.toml](../config/keybindings.toml) to rebind the focused viewer. For example, change `copy_path` to `["y"]` and `open_file` to `["v"]`. Run `make zellij-config` once to link the registry under `~/.config/dotfiles/`. Reopen an image in the same pane to reload both files. The viewer reads its keys directly, so these edits require no Kitty or skhd regeneration.

The section defines the complete set of image bindings. Omitting the entire section restores the bundled defaults. Each action takes a list of case-sensitive visible ASCII characters or the named keys `Esc`, `Enter`, and `Ctrl+C`. Use `[]` to unbind an action. Keep at least one close key and assign each key only once. The footer shows the first binding for each action that fits.

Choose programs in [zellij/file-routes.toml](../zellij/file-routes.toml). Under `[image_view.macos]` or `[image_view.linux]`, set `copy`, `open_folder`, and `open_file` independently. For example, set `open_file = ["open", "-a", "Preview"]` on macOS. Commands run on the preview host without a shell. The clipboard command reads the path on stdin. The openers receive the absolute path as their last argument. On Wayland, Linux prefers `wayland_copy` when installed. Under `[image_view.programs]`, `kitten` and `kitty` name compatible executables and `identify` accepts a command list for ImageMagick.

Manual zoom shows a still frame for PNG, JPEG, WebP, GIF, BMP, ICO and TIFF. Images that require external codecs retain the default and **f** views.

GLB, glTF, STL, OBJ and PLY files open in the same preview pane as images. Focus the model and press **h/l** to orbit left/right or **j/k** to tilt down/up. Use **+** or **=** to zoom in, **-** to zoom out, **r** to reset, **1/2/3** for wireframe, flat or Phong shading, **Space** to spin and **q** to close. Uppercase **K** toggles backface culling and **L** cycles lighting.

Run `zellij-pane preview layout.glb` from the source pane to update the preview without moving focus. Rerun it after regenerating the file to reload it and reset the camera. `zellij-pane image` remains an alias. For a full-window view directly in Kitty use `zellij-helper preview layout.glb`. The terminal set installs [Rasterminal](https://github.com/PavolUlicny/rasterminal) on the host running the viewer with `make install`. Disable it with `tools.rasterminal = false` to keep just image support.

Relative filenames resolve in the source pane's working directory. A wrapped `docs/screenshots/plan-viewer/fixture-running-overview.png` opens from that worktree. Over `zssh`, the remote host resolves files, routes them, and streams image previews to Kitty. Other files use the configured handler on that host; an unavailable application produces an error unless a fallback is configured. Files are not downloaded.

Run `make kitty-config zellij-helpers zellij-config vim-config` and reload Kitty with **Cmd+Shift+R**. On the machine running Zellij, use the managed 0.46 runtime and install Neovim, `file`, and `kitten`. Restart existing Neovim instances to register them for reuse. For a remote session, apply the helper, Zellij, and Neovim configuration on that host too. Older image-only helpers retain image hints until updated. Standalone Kitty retains its ordinary hyperlink behavior.

### File routing

Edit [the extension-routing table](../zellij/file-routes.toml), installed as `~/.config/zellij/file-routes.toml`. It is read on every selection. Extension matching ignores case and prefers the longest suffix, so `tar.gz` takes precedence over `gz`. Assign each extension once. Choose the handler independently of its fallback:

- `default`: use the host's associated application (`open` on macOS or `xdg-open` on Linux).
- `application`: launch a specific program with the configured argument array.
- `neovim`, `image`, `model`: use the existing editor or terminal preview.

HTML, HTM, and XHTML use the following policy; SSH alone does not force editor routing. To edit HTML explicitly, use Neovim directly. PDF uses `default` with no fallback.

```toml
[[routes]]
extensions = ["html", "htm", "xhtml"]
handler = "default"
fallback = "neovim"
```

The optional `fallback` is attempted once if the preferred default or background application cannot start or exits unsuccessfully within 250 ms. For a preferred `default` handler with a fallback, Linux also skips the opener when neither `DISPLAY` nor `WAYLAND_DISPLAY` is set. Without a fallback, the default opener is attempted regardless of display variables and failures are reported. Fallbacks can be `default`, `neovim`, `image`, or `model`, must differ from the preferred handler, and cannot specify another custom program. Interactive panes and built-in editor/preview handlers do not support fallback.

Unmatched files use MIME detection: HTML uses the same default-plus-editor policy, other text opens in Neovim, supported images use the preview, and other files use the default opener.

Specific applications receive separate arguments and run without a shell. Background launch is the default; `launch = "pane"` opens an interactive pane beside the source. The placeholders `{path}`, `{line}`, and `{column}` expand once, with missing positions defaulting to 1. For example:

```toml
[[routes]]
extensions = ["drawio"]
handler = "application"
command = ["drawio", "{path}"]
fallback = "default"
```

Existing configurations remain readable: `system` maps to `default`, `command` maps to `application`, and `system-or-neovim` maps to `default` with `fallback = "neovim"`. Update the native helper before using the new names.

Missing files, invalid routes, unavailable programs, and immediate application failures without a successful fallback leave an error in the temporary hint pane until Enter. A successful background launch confirms that the program started; it does not confirm that an application displayed the file. Later application failures do not trigger fallback.

## Kitty hint selection

Cmd+Shift+U opens hyperlinks and file references; Ctrl+Shift+E opens visible URLs. Cmd+Shift+Y copies a selected link destination or file reference (including line and column) to the local clipboard without opening it. All use `asdfghjkl` labels ordered from top to bottom. Unmatched text dims and labels use the active Kitty palette. Escape cancels and restores the original pane colors.


## File previews in fzf

File-oriented shell pickers use `dotfiles-preview path -- PATH`: Ctrl-T and Ctrl-O (files), Alt-C, Ctrl-U and Ctrl-Y (directories), Ctrl-G and fzf-tab (path completion), and the standalone frecent-file picker. The generic `f` selection uses the same file renderer for actual paths. Explicit `source` previews, command history, Git, process, repository and item previews remain textual and typed. Raw fzf still accepts arbitrary piped rows; Neovim fzf-lua retains its native, scrollable buffer previewer.

Select `rich-preview` (included with `workstation`) and run `make install` to install the optional document renderers. Plain shell and terminal sets are unaffected. The renderer prefers (configurable renderer priorities are tracked separately in [#669](https://github.com/lanej/dotfiles/issues/669)):

| File | Renderer | Fallback |
| --- | --- | --- |
| Source | Lumis | Plain text |
| Directory | eza | ls |
| Raster image | Kitty icat | File metadata |
| SVG | Takumi worker, or CLI if unavailable | Source |
| Markdown | Resident markdown-it → themed HTML → Takumi worker | Source |
| HTML | Takumi worker, or CLI if unavailable | Source |
| PDF | Poppler, first page | PDF text and metadata, then file type |

Graphics auto-detection currently enables inline previews in direct Kitty. For a verified capable patched Zellij session, set `DOTFILES_PREVIEW_GRAPHICS=kitty` before starting fzf. This override is also useful for testing other compatible terminals. Set `DOTFILES_PREVIEW_GRAPHICS=off` to disable graphics, or use `NO_COLOR=1`. Multiplexed and remote sessions otherwise fall back rather than assuming graphics capability. Preview output uses the fzf viewport with a one-cell margin and private, bounded cached document images. HTML and Markdown preview files are read via stdin: external resources (including relative local assets) are not granted to Takumi, scripts are not executed, and documents with unsupported styling or inaccessible resources fall back to source. The preview is a static excerpt, not a browser screenshot.

For Markdown, HTML and SVG cache misses, a lazy native Takumi worker keeps the parser, fonts and renderer resident on a private per-user Unix socket. It aborts work when a superseded fzf process disconnects, permits at most one active and one waiting request, and retires after 60 seconds idle or 256 attempts. New renders have a bounded response deadline; render failures fall back to source rather than retrying expensive work. On installations without the native worker prerequisites, the existing Takumi CLI remains the compatibility path. Set `DOTFILES_PREVIEW_WORKER=off` to explicitly use the CLI, for example when diagnosing the worker.

To measure preview performance without a terminal, run `python3 scripts/benchmark-rich-preview.py`. It measures the native parser/renderer and the actual preview entrypoint with a substituted graphics transport, separating new document renders, cache hits and startup. It does not measure Kitty/Zellij paint latency.

The same renderer can export a document without fzf:

```sh
dotfiles-preview render -o note.html -- note.md
dotfiles-preview render --width 1000 --height 700 -o note.png -- note.md
dotfiles-preview render -o card.svg -- card.html
dotfiles-preview render -o report.pdf -- report.md
```

Exports refuse to overwrite an existing output. Takumi creates PDFs; Poppler reads existing PDFs. Generated Markdown uses the active design-system colors, Takumi's bundled Latin font and the installed Geist Mono for code blocks; if Geist Mono is not installed, the compatibility path uses the bundled sans-serif face for code rather than failing. Supply additional explicit font files with repeated `--font FILE` options. Use an explicit browser for dynamic HTML or Quarto for complex computational documents. For images or models in a larger shared view, use `zellij-pane preview FILE`.

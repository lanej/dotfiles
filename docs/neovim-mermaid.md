# Mermaid in Neovim

**Mermaid fences have syntax highlighting and Sage Midnight diagram previews.** In a supported terminal such as direct Kitty, Snacks renders diagrams inside the Markdown buffer. Inside Zellij, use `:MermaidPreview` to open the diagram under the cursor in an image pane.

Flowchart node and edge labels use the theme's string color, while identifiers, arrows, and structural keywords retain their existing semantic colors.

The installed Tree-sitter grammar has incomplete Mermaid coverage: an edge label containing commas can be partially highlighted even when the diagram is valid. Previews use Mermaid CLI independently of those syntax-tree errors.

## Diagram theme

Snacks passes the generated [Sage Midnight Mermaid configuration](../design-system/generated/sage-midnight.mermaid.json) to `mmdc`. The design system owns diagram surfaces, labels, boundaries, arrows and notes; the renderer retains a transparent canvas. This named export stays Sage when the terminal preset changes. `DOTFILES_THEME_DIR` can select an alternate generated directory, as with the other Neovim theme consumers.

Run `make theme-generate` and restart Neovim after changing the theme. Snacks caches conversions by source without including renderer options, so this integration namespaces its image cache by the theme contents. A changed theme creates fresh conversions for all Snacks images; existing source and image caches remain intact. Browser installation, security settings and rendering limits remain renderer concerns.

## Preview the current diagram

Place the cursor inside a fenced `mermaid` block, then run:

```vim
:MermaidPreview
```

The command renders the current buffer contents, including unsaved edits, without changing the document. It reuses Snacks' local conversion cache. In Zellij, the existing `zellij-pane image` helper opens the rendered PNG while retaining editor focus. In a supported direct terminal, the command opens Snacks' diagram preview; automatic inline rendering remains enabled.

For example:

````markdown
```mermaid
flowchart TD
    Start[Prepare] --> Valid{Valid?}
    Valid -->|Yes| Publish[Publish]
    Valid -->|No| Hold[Keep previous version]
```
````

## Install support

**Select the `editor` set and run `make install`.** It includes Mermaid CLI and ImageMagick. Neovim's shared parser list installs `mermaid`, `markdown`, and `markdown_inline`; the legacy fenced-code syntax list also includes Mermaid. Both `editor` and the broader `workstation` set provide the rendering dependencies. A machine-level `tools.mermaid = false` override still disables CLI installation while keeping source highlighting.

For an existing editor session, install the missing parser and reopen the buffer:

```vim
:TSInstall mermaid
```

Check rendering prerequisites with:

```vim
:checkhealth snacks
```

Mermaid uses `mmdc` and its Chromium runtime; Snacks also uses ImageMagick to inspect the output. Missing `gs` affects PDF rendering, and missing `norg` or `vue` parsers affect those document formats. They do not prevent Mermaid diagrams in Markdown.

## Command-line defaults

With `tools.mermaid = true`, run `make install` to install Mermaid CLI and make Sage Midnight the default. If Mermaid CLI is already installed, `make mermaid-config` applies just the launcher and theme. It links the generated theme to `${XDG_CONFIG_HOME:-$HOME/.config}/mermaid/config.json` and preserves an existing config there.

```sh
mmdc -i diagram.mmd -o diagram.png
mmdc -i diagram.mmd -o diagram.svg -b transparent
mmdc -i diagram.mmd -o diagram.png -t default
```

Use `-c` for a separate Mermaid config, `-t` for a built-in theme, or `-b` to override only the canvas color. Check `command -v mmdc` in the environment that calls it. If a service, editor, or version manager puts another copy first on `PATH`, point it to the launcher at `~/.local/bin/mmdc`. For a service with its own `XDG_CONFIG_HOME`, run `make mermaid-config` with that same setting to enable the theme there.

Managed npm upgrades use a separate prefix. Setup recognizes the previous npm launcher under `~/.local/bin` and keeps its package available. It reports a conflict if another program owns that launcher path.

## Zellij compatibility

**The current patched Zellij build supports image panes but lacks the Unicode-placeholder placement mode required by Snacks inline images.** Keep Snacks' terminal detection enabled. Forcing it to identify Zellij as Kitty does not add the missing protocol support.

The `:checkhealth snacks` errors about Zellij and the graphics protocol therefore remain expected inside Zellij. `:MermaidPreview` uses ordinary image placements through `zellij-pane image` and does not change Snacks' support declaration. Direct Kitty supports the inline path.

See [Snacks image support](https://github.com/folke/snacks.nvim/blob/882c996cf28183f4d63640de0b4c02ec886d01f2/docs/image.md) and [Zellij's Unicode-placeholder implementation proposal](https://github.com/zellij-org/zellij/pull/5531).

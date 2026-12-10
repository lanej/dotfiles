# Kitty hint picker

The URL and link/file shortcuts use a Kitty launcher to start the local Go picker with a formatted screen snapshot. The source pane stays visible until the picker has drawn its first frame. The picker uses the already configured `KITTY_LISTEN_ON` Unix socket to query the palette and route selected destinations. It never enables remote control or changes socket permissions.

## Install

`make install` builds and installs `~/.local/bin/hint-native` when Kitty is selected and `kitty` is on `PATH`; it skips the build when `kitty` is absent, including on SSH hosts. Install Kitty 0.50.0 or 0.51.1 separately and put `kitty` on `PATH` for the build; full installation supplies Go and Python. For a targeted rebuild, run `make kitty-native-hints` with a supported Kitty version, Go 1.26.2 or newer, and Python 3.11+ on `PATH`. The build verifies the pinned source archive matching the installed Kitty version and tests the helper before replacing the executable.

When upgrading separately from `make install`, rebuild the native helper before applying `make kitty-config` and reloading Kitty. The launcher waits for the helper's readiness signal, which older helpers only send on successful startup.

Both Ctrl+Shift+E (URL picker) and Cmd+Shift+U (link/file picker) recognize printed URLs and OSC 8 hyperlinks, including mixed output from coding agents. Explicit OSC 8 destinations take precedence when a printed URL overlaps their visible label; distinct printed occurrences remain independently selectable. Cmd+Shift+U additionally recognizes files in the originating Zellij pane and routes them through its file receiver. Only actual OSC 8 hyperlinks use Kitty's `allow_hyperlinks` policy; plain URLs use the configured URL opener. Escape cancels; ordinary mouse clicks select highlighted targets.

The Zellij receiver resolves candidates in the source pane’s working directory and host before the picker assigns labels. It resolves the selected file again before opening it. Update both the picker and the receiver on each Zellij host to enable file hints. The receiver validates the ticket and source pane; the picker also checks the source Kitty window and cursor marker immediately before dispatch. A successful socket write is not a confirmation that the receiver opened the file. The existing socket API cannot make the marker check and send a single atomic operation.

Kitty's public action interface differs from its private hyperlink callback. For `allow_hyperlinks ask`, the helper does not bypass confirmation; use ordinary Kitty link activation instead. Remote file links require the Zellij receiver. The standard URL action preserves Kitty's configured opener. ANSI sized text and other unsupported screen controls are not guaranteed to reproduce cell geometry; such snapshots fail explicitly rather than selecting from a corrupted frame.

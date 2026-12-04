# Zellij

My Zellij setup uses **Ctrl-f** as the prefix, Vim-style navigation, and one top tab bar. Start with the [keybinding map](zellij-keybinds.mdx), or choose a feature below.

The built-in [Nord preset](design-system/nord.mdx) documents the palette and current native theme examples.

## Start a session

Enable Zellij in your [machine settings](configuration.md), then install the selected tools with `make install`. The guides below describe the managed modern configuration.

```sh
zj
zj work
```

After pulling helper or status plugin updates, run `make zellij-status zellij` to rebuild the commands and status plugin and refresh their links. For the orange mode indicators, run `make zellij-runtime zellij-status zellij` with the patched runtime selected, then start a fresh session. Full `make install` includes the build for the selected runtime.

`zj` attaches to or creates `main`; `zj work` chooses a session named `work`. **Ctrl-f d** detaches and keeps programs running. Run the same command to return.

If a first-use permission prompt appears in the top bar, focus it with **Ctrl-f k** and press **y**. After updating Zellij or its configuration, start a new session to use the new features; finish or save work before restarting older sessions.

## Familiar keys

Press **Ctrl-f**, release it, then press the next key. While Zellij waits for the next key, an orange line frames the window and the tab bar stays visible. Entering copy mode with **[** or **e** moves the orange outline to the focused pane. Uppercase letters need Shift. **Esc**, **Enter**, or **Ctrl-c** cancels the prefix. Most shortcuts immediately return control to the application.

![Normal focus, the orange window outline after Ctrl-f, and the orange pane border in copy mode](images/zellij-mode-frames.png)

The [keybinding map](zellij-keybinds.mdx) lists shortcuts, aliases, and keys inside modes. **Ctrl-f p** pastes copied session text; **Ctrl-f Y** searches earlier yanks; **Ctrl-f Ctrl-p** switches tabs. The shared popup uses **Ctrl-f P**.

<span id="smart-pane-navigation"></span>

## Navigation

| Feature | Use it to… |
| --- | --- |
| [Smart pane navigation](zellij/smart-navigation.mdx) | Move through editor splits and terminal panes with the same keys |
| [Status bar and tab titles](zellij/status-bar.mdx) | Read tab positions, activity, and keyboard modes |
| [Tab picker](zellij/tab-picker.mdx) | Find a tab and preview its panes |
| [Session picker](zellij/session-picker.mdx) | Switch between running workspaces |
| [Swap tabs](zellij/tab-swap.mdx) | Exchange two tab positions |

<span id="equalize-layout"></span>

## Pane arrangement

Inactive panes have a subtle gray border from the theme's `border.passive` role, with readable pane titles. The focused pane keeps its focus color, and prefix and copy modes keep their existing indicators.

| Feature | Use it to… |
| --- | --- |
| [Move a pane](zellij/move-pane.mdx) | Move one running pane into a new or existing tab |
| [Gather panes](zellij/gather-panes.mdx) | Bring a tab's live panes into another tab |
| [Equalize panes](zellij/equalize.mdx) | Balance a row or column, or choose a layout |
| [Golden-ratio sizing](zellij/golden-ratio.mdx) | Size a full-height left pane for comfortable work |

## Shared popup and session shutdown

| Feature | Use it to… |
| --- | --- |
| [Shared popup](zellij/shared-popup.mdx) | Keep a scratch shell across tabs and sessions |
| [Command palette](zellij/command-prompt.mdx) | Complete and run actions, or find a live pane, tab, or session |
| [Create and rename sessions](zellij/sessions.mdx) | Open or name a workspace |
| [Detach one client](zellij/detach-client.mdx) | Disconnect a selected view while leaving programs running |
| [Shut down a session](zellij/shutdown.mdx) | Deliberately end one session with confirmation |

## Forwarded SSH agents

Use [SSH and forwarded agents](zellij/ssh-agent.mdx) to open remote workspaces and reconnect without losing authentication in existing panes. The same page covers the shared popup and 1Password agents.

<span id="keyboard-selection-and-paste"></span>
<span id="native-agent-status-and-attention"></span>
<span id="inbox-notices-and-history"></span>

## Text and attention

| Feature | Use it to… |
| --- | --- |
| [Copy and paste](zellij/copy-paste.mdx) | Select scrollback text and choose the right paste source |
| [Attention and triage](zellij/attention.mdx) | Visit requests, watch output, and mute panes |
| [Notifications and history](zellij/notifications.mdx) | Review events with a preview of their source panes |

## History and recovery

Detaching preserves running programs. After a session exits, the session manager may offer to reconstruct its layout and rerun commands; that does not restore program memory. The fuzzy session picker lists running sessions only.

Scrollback keeps up to 100,000 live lines per pane and up to 10,000 lines for recovery. A crash can lose recent output. The shared popup does not restore its running work after a server exit or reboot.

The patched runtime supports `hide_scroll_indicator_when_idle`, which defaults to `false` to preserve upstream behavior. This configuration sets it to `true`, hiding the `SCROLL` counter on active and inactive panes at live output. Scrolling back shows the position; returning to the bottom hides it again. Floating-pane pin controls are unchanged. After updating, run `make zellij-runtime` and restart existing session servers to load the new runtime. The option can then be changed by reloading configuration. Release and main runtime choices keep their upstream display.

## Differences that remain

Older installations may use the legacy configuration: tab numbering starts at 1, several custom shortcuts are unavailable, and copying differs. See [legacy differences](zellij-keybinds.mdx#legacy-configuration) when your keys do not match.

Moving a live pane to another session, exact cell sizing, and tmux's timed repeat window are not supported. The relevant feature pages explain the alternatives.

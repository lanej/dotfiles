# Open useful shared views

## Put useful work beside the conversation

Open a pane when a persistent shared view helps: a test run, log tail, diff, file, or terminal UI the user can inspect while discussing it. Reuse a suitable task-owned pane when practical. Give new panes a meaningful title and explicit working directory. Launch the command directly instead of typing it into someone else's shell.

The installed runtime can create a pane without changing any client's focus:

```sh
zellij-pane open --session "$zellij_session" --tab "$zellij_tab_id" \
  --name "Review diff" -- git --no-pager diff --color=always
```

Open defaults to the current working directory, preserves focus, passes command arguments literally, and returns the verified new pane ID. Set `--cwd DIR` when needed. Commands run in the session server's environment. Retain the pane ID and inspect its contents before reporting the result. If creation has an uncertain outcome, inspect before retrying so a lost response does not create duplicate panes.

The helper runs the command in a persistent interactive shell, reports its exit status in that pane, and leaves a prompt after completion. This keeps the view navigable with the installed plugin; a created pane ID confirms creation, not successful command completion. Opening a pane does not broaden authorization for the command it runs. Native `new-pane --close-on-exit` remains useful for disposable views.

## Preview images and 3D models

For a request like “show me the packing layout”, prefer the model when the user wants to inspect it from different angles. Run the command on the host containing the file and the verified Zellij session. Choose one file at a time.

```sh
zellij-pane preview --session "$zellij_session" --tab "$zellij_tab_id" \
  /absolute/path/to/layout.glb
```

Use the same command for an image. The tab has one shared preview pane. Each invocation replaces its contents without taking focus, even for a regenerated file at the same path. Verify the returned pane ID and avoid replacing someone else's active review. Reopening a model resets the camera.

GLB, glTF, STL, OBJ and PLY use Rasterminal. Tell the user to focus the preview and use `h`/`l` for left/right, `j`/`k` for down/up, `+`/`-` for zoom, `r` to reset, `1`/`2`/`3` for wireframe/flat/Phong, and `q` to close. Images use Kitty's `icat` and also accept Escape or Enter to close. The older `zellij-pane image` command remains available.

The helper checks for the viewer before changing the preview and installs nothing. If Rasterminal is missing, report that and offer an existing image when useful. Verify visible pixels with a capture or user observation before claiming rendering succeeded.

Tell the user where the view is and what it shows, for example: “Opened ‘Review diff’ in tab ‘backend’, pane terminal_12; the changes are visible there.” Refer to observed pane contents in the discussion rather than asking the user to copy text the agent can already read.

---
name: preview
description: Use when showing, comparing or troubleshooting images and 3D models in Kitty or Zellij, choosing an export for visual review, or explaining zellij-helper preview and zellij-pane preview.
---

# Preview images and 3D models

Use the requested file from the intended revision. Choose a screenshot for a fixed view and a model when the reviewer needs to inspect other angles. For text, data, logs or documents in Zellij, read [File review](../zellij/references/file-review.md).

## Choose the terminal

Run on the host that can read the file and its dependencies, including over SSH. Pass one path at a time. Check the command's `--help` for the installed interface.

**Standalone Kitty** runs the viewer in the foreground of the current terminal. Use an interactive terminal available for the review. If there is no shared terminal, provide the command and explain what the user can inspect.

```sh
zellij-helper preview ./layout.stl
```

**Shared Zellij** keeps the caller's focus and prints a pane ID. First read [Context](../zellij/references/context.md) and [Shared workspace](../zellij/references/workspace.md) to verify the session, tab and ownership. Reuse the tab's preview only when it is available for this task.

```sh
zellij-pane preview --session "$zellij_session" --tab "$zellij_tab_id" ./layout.stl
```

From a verified source pane, `zellij-pane preview ./layout.png` uses the same tab. Rerun after writing the file, even at the same path. Switching between images and models updates the same pane. Confirm the returned ID and ask the reviewer to focus that pane for controls. The older `zellij-pane image` alias still works.

## Inspect the result

**Images** use Kitty's `icat`. Large images shrink proportionally to fit and recenter on resize. Small images stay at native size. A 4 × 4 PNG should remain tiny. Focus the preview and press `f` to fit including enlargement, `+` or `=` and `-` to zoom, `hjkl` to pan, `1` for actual pixels, or `0` or `r` to reset. Manual zoom shows a still frame. Files that require external codecs support fit and reset only. Close with `q`, Escape or Enter.

**Models** use Rasterminal. Zoom changes the camera view and leaves the mesh dimensions intact.

| Keys | Action |
| --- | --- |
| `h` / `l`, `j` / `k` | Orbit left / right, down / up |
| `+` or `=`, `-` | Zoom in, out |
| `r`, Space | Reset the camera, toggle spin |
| `1` / `2` / `3` | Wireframe / flat / Phong |
| `K` / `L` | Toggle culling / cycle lighting |
| `q` | Close the viewer |

## Choose a model for the question

Prefer an existing export. When generating one is in scope, choose by what needs to survive the handoff.

- **STL** works for shape and for comparing the same mesh in Zellij and GitHub. Use ASCII STL for an inline GitHub `stl` fence. Record units separately. Avoid relying on colors or part identities.
- **GLB or glTF** can carry separate parts, materials and colors. Prefer a self-contained GLB for handoff. Check any external buffers and textures on the viewing host.
- **OBJ** is useful for an existing mesh export. Keep referenced MTL files and textures at their relative paths.
- **PLY** can carry vertex or face colors. Confirm the export contains faces before treating it as a surface.

If two cartons look like one, inspect the exported boundaries and compare another angle or renderer. Wireframe shows triangle edges, including diagonals inside a single face. For a clearer review, give parts distinct materials in the exporter or label a separate exploded view. Preserve the actual positions for fit checks. If the same file loses detail only in the terminal, check the viewer's shading, lighting and supported features.

## Compare and hand off

Reuse the task's preview pane for iterations. Reopening a model resets its camera. For a visual comparison, match orientation, zoom, viewport and render mode. If both versions must stay visible, a labeled pair of matched images can share one preview.

For an authorized PR comparison, use the exact reviewed file for the interactive view and capture the terminal displaying that revision. Check the audience before publishing. Identify any conversion, simplified mesh or illustrative spacing. A screenshot preserves the chosen view while the model lets reviewers inspect other angles.

Inspect an actual screen capture or obtain a user observation before claiming that pixels rendered. A pane ID confirms the target and a text capture can expose an error. Neither establishes visual fidelity. Point out one detail to inspect and the key that reveals it.

## If the preview fails

- Check the resolved path and file type on the viewing host. The default model extensions are GLB, glTF, STL, OBJ and PLY. Other paths go to the image viewer. For an unexpected route, inspect the host's Zellij file routes and any filename changes after resolving symlinks.
- Check for `kitten` or `kitty` for images and `rasterminal` for models on that host. The helpers install nothing. If a viewer is missing, offer a matching existing screenshot or the original file and identify what remains unverified.
- If an update appears stale, verify the output revision and pane ID before retrying. Check for an error in the pane and preserve other active reviews.

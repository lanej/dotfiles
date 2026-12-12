# Review files together

Start with the question the user wants to answer. Honor a requested file or format. When several outputs exist, choose the smallest view that makes the decision clear. Check that it comes from the intended revision or run.

Read [Shared views](shared-views.md) for commands and keyboard controls. Use `zellij-pane open` for a command and `zellij-pane preview` for an image or model. Kitty file hints have additional routes, including Neovim for text and the host's system opener for PDFs. Check `$XDG_CONFIG_HOME/zellij/file-routes.toml` (normally `~/.config/zellij/file-routes.toml`) for overrides. Over SSH, a remote system opener cannot put a file on the user's desktop.

## Choose the view

| Review question | What to show | What to check |
| --- | --- | --- |
| What changed in the code or prose? | A scoped diff or the relevant lines in a read-only file view | Identify the base and candidate. Include enough surrounding context to interpret the change. |
| Why did this run fail? | The relevant log interval or a live tail for an ongoing run | Match the run ID and timestamp. Find the first causal error and check the final outcome. |
| Did the numbers improve? | A focused table from CSV, JSON or other structured output | Align records by stable key. Show units, denominators and deltas. Check for missing rows before comparing totals. |
| Does the document or page look right? | The rendered Markdown, HTML or PDF in its intended viewer, or a PNG of the relevant page in the preview pane | Check wrapping, clipping and missing assets at the intended size. Use the live page for interaction. |
| What does the user see? | A real screenshot or exported image such as PNG, JPEG or WebP | Check dimensions and scale. For SVG or fine details, compare with the target renderer at the requested size. |
| How do the parts fit? | A rotatable mesh in the preview pane | Inspect multiple angles and switch between shading and wireframe. Verify dimensions, clearances or collisions against coordinates or a geometry check. |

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

Point to the pane and one concrete detail to inspect. Separate what was observed from what was measured. If the viewer or capture is unavailable, offer an existing image, a relevant data excerpt or the original file and state which question remains open.

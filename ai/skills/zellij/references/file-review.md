# Review files together

Start with the question the user wants to answer. Honor a requested file or format. When several outputs exist, choose the smallest view that makes the decision clear. Check that it comes from the intended revision or run.

Read [Shared views](shared-views.md) for commands and [Preview](../../preview/SKILL.md) for image and model formats, controls and visual comparisons. Kitty file hints have additional routes, including Neovim for text and the host's system opener for PDFs. Check `$XDG_CONFIG_HOME/zellij/file-routes.toml` (normally `~/.config/zellij/file-routes.toml`) for overrides. Over SSH, a remote system opener cannot put a file on the user's desktop.

## Choose the view

| Review question | What to show | What to check |
| --- | --- | --- |
| What changed in the code or prose? | A scoped diff or the relevant lines in a read-only file view | Identify the base and candidate. Include enough surrounding context to interpret the change. |
| Why did this run fail? | The relevant log interval or a live tail for an ongoing run | Match the run ID and timestamp. Find the first causal error and check the final outcome. |
| Did the numbers improve? | A focused table from CSV, JSON or other structured output | Align records by stable key. Show units, denominators and deltas. Check for missing rows before comparing totals. |
| Does the document or page look right? | The rendered Markdown, HTML or PDF in its intended viewer, or a PNG of the relevant page in the preview pane | Check wrapping, clipping and missing assets at the intended size. Use the live page for interaction. |
| What does the user see? | A real screenshot or exported image such as PNG, JPEG or WebP | Check dimensions and scale. For SVG or fine details, compare with the target renderer at the requested size. |
| How do the parts fit? | A rotatable mesh in the preview pane | Inspect multiple angles and switch between shading and wireframe. Verify dimensions, clearances or collisions against coordinates or a geometry check. |

## Hand off the review

Point to the pane and one concrete detail to inspect. Separate what was observed from what was measured. If the viewer or capture is unavailable, offer an existing image, a relevant data excerpt or the original file and state which question remains open.

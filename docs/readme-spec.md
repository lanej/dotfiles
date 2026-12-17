# README specification

The root [README](../README.md) is the front door to this repository, not its full manual or changelog. A reader should quickly understand what the workspace is, see what it feels like to use, decide whether it fits their needs, and find a safe way to install it.

## Information architecture

Keep the following reading order. The versioned [machine-readable contract](readme-contract.json) defines the current section IDs, navigation, essential guide links, installation sequence and screenshot slots. Revise it deliberately when changing the intended structure; routine copy edits need not change it.

| Section | Reader's question | Content |
| --- | --- | --- |
| Introduction | What is this, and is it for me? | Identity, supported platforms, core tools, a short first-person description, and direct links to documentation, installation, configuration, and the tech radar. |
| Workspace | What makes this setup worth using? | A representative terminal view, the directory/worktree and Neovim file pickers, and a concise overview of the main workflows. |
| Installation | How do I get started safely? | Prerequisites, clone and initialize, choose a configuration, preview the plan, install. Commands must match the current installer. |
| Configuration sets | How much of it do I need? | Default behavior, major opt-in bundles, and a minimal override example. Link the complete catalog. |
| Everyday use | How do I use and update it? | The usual update path, high-value commands, and pointers to deeper guides. |
| Further reading | Where do I learn more? | A compact, task-oriented index into the documentation. |

Lead with outcomes, not component inventories or implementation history. Use short paragraphs, descriptive links, and small tables only when readers benefit from comparing like items. Avoid repeating a workflow description in prose, a screenshot caption, and a table. The [guides](documentation-site.mdx) own details; the README provides orientation and links. Use the project’s established terminology and first-person voice.

## Visual contract

The screenshots are evidence of the workspace experience, not decoration. Maintain a small set of representative views rather than accumulating a screenshot for every feature. The current primary views are the Zellij session, directory/worktree navigation, and the default Neovim Workspace picker. Additional modes, edge cases, and alternate layouts belong in their respective guides.

- Use the current native configuration and the shared [Sage Midnight theme](design-system.mdx), with the actual terminal font or a faithful rasterization of its observed cells. No mockups, fabricated Git state, substituted glyphs, stale themes, or missing-glyph boxes.
- Choose realistic, non-sensitive fixtures that show the capability: a populated worktree with meaningful Git changes and project context; matching files, artifacts, status/counts, and a syntax-highlighted preview; a terminal session with recognizable tab and agent state. Synthetic fixture projects are fine; the UI and its behavior must be real.
- Compose for the result, not the entire test harness: capture at a suitable native terminal width, preserve relevant borders and titles, crop only unrelated surrounding editor or terminal space, and avoid excessive blank space, clipped data, disposable test-path noise, or empty previews.
- Use high-resolution raster PNGs for the primary captures (at least 780 pixels wide, twice the target mobile viewport); this enforces a minimum raster resolution, not visual legibility. Use the terminal's Nerd Font glyphs. Keep text and icons crisp at normal inline size; capture a narrow native layout rather than simply shrinking a wide terminal. Check readability on mobile (around 390 CSS pixels) as well as desktop. The key information should remain visible without opening the image separately.
- Use concise descriptive alt text, repository-relative image paths, and links to the relevant guide. Store durable assets under `docs/images/`; use the same current image in guides where it represents the same UI. Do not add screenshots that repeat an already illustrated capability.

## Keep it current

When changing something represented in the README (a command, default behavior, workflow, or visible UI), check the relevant summary and image against the implementation. Update stale prose or recapture affected views in the same change. If a representative capture cannot be produced or verified, do not record it as reviewed; identify the blocker in the PR. An unchanged screenshot does not need recapturing just because unrelated code changed.

Before publishing a README change, review the full rendered page, not just the modified region or individual image:

- Confirm that the identity, supported platforms, installation and quick navigation remain discoverable.
- Confirm commands, tool names, defaults, links and screenshot captions against the current source or canonical guides.
- Inspect the desktop and narrow render in GitHub-style Markdown. Verify real images load, text remains legible, glyphs render, and screenshots retain their useful content and consistent composition.
- Remove duplicate prose, obsolete images or references, and feature-specific material better placed in a guide.
- Make any intentional change to this information architecture or visual contract explicit in the same PR.

## Enforcement

Run from the checkout (install the website's locked dependencies first with `bun install --cwd website --frozen-lockfile --ignore-scripts`; the README check uses the pinned Bun release and existing npm lockfile):

```sh
bun run --cwd website readme:check
bun run --cwd website test:readme
```

The **Check README contract** CI job is non-advisory and runs only when the root README, contract, checker, referenced local files, screenshot assets or declared rendering inputs change. Manual runs are also available. It checks the current structure, essential links and install command order, local link and heading targets, screenshot placement/link/alt text, PNG decode and minimum resolution, and screenshot freshness. The broader documentation-site workflow remains advisory on PRs.

Each view in the manifest lists scoped rendering inputs and the screenshot asset. The recorded digest changes whenever those bytes or the matched input paths change, independent of Git history. The initial digests establish the current screenshot baseline. When the checker reports a stale view, inspect the real UI and compare it with its documentation capture. Recapture if necessary, then explicitly record review for that view:

```sh
bun run --cwd website readme:review -- worktrees
```

Commit the updated digest with the change. The other view IDs are `zellij` and `neovim-workspace`. Do not run the review command merely to silence the check. The fingerprint is an explicit review acknowledgment, not proof of recapture or visual quality; source dependencies are scoped to the listed inputs, and a new rendering dependency must be added when introduced. The remaining visual and editorial checks require judgment. Keep the workflow path filter synchronized with the manifest and README links. Because GitHub skips path-filtered workflows on unrelated changes, do not configure this status as an unconditional required check; a repository-wide merge gate would need an always-reporting job with conditional execution.

This specification governs the README's purpose and acceptance criteria, not its exact wording, pixel dimensions beyond the resolution floor, or implementation. Change the specification when the intended experience changes; do not grow it to encode one-off formatting preferences. Follow the existing [PR guidance](pull-requests.md) for review and evidence.

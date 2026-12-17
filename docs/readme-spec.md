# README specification

Treat the root [README](../README.md) as a curated product homepage, not a changelog or feature inventory. It should explain the workspace, show why it is worth using, and help someone get started safely. The guides own implementation details, complete workflows, alternate modes and troubleshooting.

## Change discipline

- Leave the README alone for routine feature work. Update the appropriate guide instead.
- Change it when the reader's understanding of the workspace, its major capabilities or installation materially changes.
- Replace, consolidate or remove existing content before adding more. An addition must earn its place in the whole document, not merely describe the latest PR.
- Keep the introduction and workspace overview ahead of installation, configuration, everyday use and further reading. Preserve the established identity and make the next action easy to find.

## F-pattern scanning

Lead headings and opening sentences with the task or outcome. Put the distinguishing words at the left edge of each row or bullet. Bold short phrases selectively. Use tables for comparisons and code blocks for commands. Scan only the headings, bold phrases and screenshots in the rendered page. Can you tell what the workspace does and how to get started?

Keep the first screenshot within 50 words of prose. Give each screenshot at most 35 words in the immediately preceding paragraph. Limit paragraphs to 60 words and the gap between successive screenshots, tables or code blocks to 150 words. In Installation, reach the first shell block within 40 words, even across subheadings.

These local limits count prose including inline code and link labels. Headings, header navigation, the logo, image metadata, table cells and fenced code are excluded. The overall budget still includes table and code content. The checker reports the offending line and word count. Review the phrasing and visual hierarchy by eye.

## Visual quality

A few representative native screenshots should show the actual workspace and its distinctive workflows. Additional modes and detailed examples belong in guides. Use current Sage Midnight styling and proper glyphs; select meaningful, populated examples, crop unrelated space, and check the full rendered README at desktop and mobile widths. Recapture when the visible experience materially changes, not every time implementation code changes. Do not add a screenshot merely because a feature ships.

## Mechanical guardrails

The [small contract](readme-contract.json) sets a stable section order, a word budget and a maximum of three screenshots (the decorative project logo does not count). These are ceilings, not targets. The checker also validates repository-relative links and anchors, local image decoding and screenshot alt text.

Run from the checkout after installing the website's locked dependencies:

```sh
bun install --cwd website --frozen-lockfile --ignore-scripts
bun run --cwd website readme:check
bun run --cwd website test:readme
```

CI runs when the README, its images, specification or checker changes; it is not triggered by unrelated implementation changes. Link validation occurs when the check runs, not on every possible linked document change. Visual composition, factual accuracy and editorial significance require review, not fingerprints or exact prescribed copy. Revise the budget or structure only for an intentional editorial decision, not to make an incremental feature addition pass. Follow the existing [PR guidance](pull-requests.md).

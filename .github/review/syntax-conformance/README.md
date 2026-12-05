# Native syntax evidence

`charmed-native.png` renders observed ANSI cell grids from Charmed's production `text.Syntax` and `text.CodeBlock` paths. It shows the shared TOML, JSON, and YAML fixtures; it is a native component capture, not a full interactive terminal screenshot. The companion JSON records source, theme, renderer, revision, and grid identities for each panel.

The captures use [Charmed revision 72f0eb1](https://github.com/lanej/charmed/commit/72f0eb173fbe984395910ca0a48b61186c1449cf) with Chroma 2.27.0 and its bundled Sage theme. Foreground, background, and typography come from the captured cells; terminal defaults resolve through the Sage palette. The preview adds panel labels and removes empty rows around each component.

Run the [shared native audit](../../../docs/design-system/syntax-conformance.md) to regenerate the machine-readable findings and individual SVG/cell captures, including the Python and TypeScript fixtures. The audit retains explicit native grammar limitations separately from conforming cases.

## TypeScript review examples

`syntax-review-fixes.png` shows array-contained object keys, private identifiers, and quoted Unicode escapes through native Codex, Charmed source, and Charmed code-block captures. Its companion JSON includes the source text and unmodified native payloads. The Charmed panels use [revision d75e88f](https://github.com/lanej/charmed/commit/d75e88f77a6d9d9bca90236dd2ebdbac11d9c13f); Codex uses the pinned production component and generated Sage theme. Each panel preserves its renderer's observed styles, including the code-block background.

## Shell review examples

[Shell highlighting before and after](shell-syntax-fixes.png) compares the same source excerpts in five native captures. Each side uses the observed terminal cells from that run. The syntax audit artifacts include the complete ANSI output and cell grids for every renderer and both shells.

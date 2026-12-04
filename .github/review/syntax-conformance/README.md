# Native syntax evidence

`charmed-native.png` renders observed ANSI cell grids from Charmed's production `text.Syntax` and `text.CodeBlock` paths. It shows the shared TOML, JSON, and YAML fixtures; it is a native component capture, not a full interactive terminal screenshot. The companion JSON records source, theme, renderer, revision, and grid identities for each panel.

The captures use [Charmed revision 72f0eb1](https://github.com/lanej/charmed/commit/72f0eb173fbe984395910ca0a48b61186c1449cf) with Chroma 2.27.0 and its bundled Sage theme. Foreground, background, and typography come from the captured cells; terminal defaults resolve through the Sage palette. The preview adds panel labels and removes empty rows around each component.

Run the [shared native audit](../../../docs/design-system/syntax-conformance.md) to regenerate the machine-readable findings and individual SVG/cell captures, including the Python and TypeScript fixtures. The audit retains explicit native grammar limitations separately from conforming cases.

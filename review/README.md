# Fuzzy matching review evidence

Native comparisons for dotfiles PR #491 / issue #490.

- Product head: `ffbf54932cca6cae9776aa469820581d3669088e`.
- CI capture checkout: `b5c5db6de7c5c6a309caab52561a59337a7c3848` (the pull request merge checkout).
- Native run: https://github.com/lanej/dotfiles/actions/runs/47161039395
- Complete native artifact: https://github.com/lanej/dotfiles/actions/runs/47161039395/artifacts/15753187904
- Artifact ZIP SHA256: `0d10b6473fb4277be0c671609770e969f59f36ccd0b00ee4007c4764b2c7e1e8`.

The fuzzy PNGs replay the observed terminal-cell SVG captures. They show the top nine rows of the same 112×25 terminal fixture for each consumer, with tool labels added. Colors, glyphs, and cell positions come from the native captures; CJK glyphs use Noto Sans CJK JP when rasterized. The full canvases, ANSI streams, grids, assertions, and provenance remain in the CI artifact. Both presets passed every native semantic assertion and exact artifact replay.

The directory image shows the result rows from the existing native directory-picker detector with `/pmt` active. Sage and Nord were captured through the actual Go component; the final-head Directory picker workflow also verifies both presets. The image crops the results area from each wide native SVG.

Atuin's differing colors are intentional evidence of its documented native API limitation. The production branch does not contain these review images.

# Fuzzy matching review evidence

Native comparisons for dotfiles PR #491 / issue #490.

- Product head: `341f23b27279ec46a40e5dd872b6b68e2147f8a8`.
- CI capture checkout: `c9b471cdb294c63eb0b3a9efcd492ef44830a359` (the pull request merge checkout).
- Native run: https://github.com/lanej/dotfiles/actions/runs/47167872883
- Complete native artifact: https://github.com/lanej/dotfiles/actions/runs/47167872883/artifacts/15755494208
- Artifact ZIP SHA256: `39b5467811d83a42821402ae2e187482ed3e91b2b7019fa85edd46c4b01aefcd`.

The fuzzy PNGs replay the observed terminal-cell SVG captures. They show the top nine rows of the same 112×25 terminal fixture for each consumer, with tool labels added. Colors, glyphs, underlines, and cell positions come from the native captures; CJK glyphs use Noto Sans CJK JP when rasterized. The full canvases, ANSI streams, grids, assertions, and provenance remain in the CI artifact. Both presets passed every native semantic assertion and exact artifact replay.

Neovim command history uses its Vim grammar; buffer lines and live grep use the same text as Bash source. Matched characters keep syntax foregrounds with native underline emphasis. Atuin's differing colors reflect its documented native API limitation.

The unchanged directory image shows the result rows from the existing native directory-picker detector with `/pmt` active. Sage and Nord were captured through the actual Go component at product head `ffbf54932cca6cae9776aa469820581d3669088e`; the Directory picker workflow at that head also verified both presets. The image crops the results area from each wide native SVG. This revision changes Neovim syntax and its fixtures; the directory renderer is unchanged.

The production branch does not contain these review images.

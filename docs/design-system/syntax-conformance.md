# Syntax conformance

The syntax audit checks whether the same reading task receives the same semantic
treatment across native renderers. Its shared catalog covers JSON, TOML, YAML,
Python, TypeScript, Bash, Zsh, Rust and Go. The Rust/Go cases are currently scoped
to native Tree-sitter and bat consumers with relevant fixtures; they do not
imply equivalent support from every other renderer. Expected roles are independent
of the mappings being checked, so inconsistencies remain visible as failures.

This implements the [coding stylesheet's](coding.mdx) semantic-consistency,
minimal-scope, and restrained-typography rules. It does not measure reading speed
or establish a usability benefit.

## Shared expectations

[syntax-cases.toml](../../design-system/syntax-cases.toml) defines the cases,
native consumers, fixtures, and narrow capability limits. Each case names a
reading task and an existing semantic role. Its examples select one exact token
within a unique, single-line source excerpt in each applicable language. The
same case is evaluated for every declared consumer; missing captures remain
visible.

| Reading task | Role | Counterexample |
| --- | --- | --- |
| Find field names, including quoted and nested keys | `syntax.member` | Quoting a TOML key turns it into string-colored content. |
| Read literal text | `syntax.string` | The strings `"true"`, `"null"`, or `"raise"` acquire their unquoted token roles. |
| Distinguish scalar values | `syntax.boolean.true`, `syntax.boolean.false`, `syntax.null`, `syntax.number` | YAML `true` loses the distinction available in JSON. |
| Find TOML sections | `syntax.section` | Quoted section names become ordinary strings or section names become bold. |
| Locate encoded characters | `syntax.escape` | An escape's accent spreads to the text on either side. |
| Follow YAML anchor names and aliases | `syntax.variable.reference` | The two ends of the named reference use unrelated roles. |
| Read an explicit YAML type | `syntax.type` | A tag uses the keyword role or colors its scalar value. |
| Read neighboring separators and markers | `text` | A key, reference, or section accent spreads onto punctuation. |
| Find explicit return, raise, and throw sites | `syntax.exit` | An exit's exception value also becomes copper. |
| Trace declarations, branches, loops, and handlers | `syntax.keyword` | A broad native scope gives `try`, `await`, `yield`, `break`, or `continue` the exit accent. |
| Read builtin and user-defined types | `syntax.type` | TypeScript `number` receives numeric-literal color, or a named type is treated as a callable. |
| Find callable declarations and calls | `syntax.function` | A callable member loses its role at a call site. |
| Separate interpolation boundaries from their contents | `syntax.interpolation`, `syntax.variable`, `syntax.string` | The boundary accent spreads to the embedded variable or the following literal text. |
| Read comments and annotations | `syntax.comment`, `syntax.annotation` | Exit words in a comment acquire a statement role, or a decorator accent spreads to its arguments. |
| Follow shell parameters and command substitutions | `syntax.variable.reference`, `syntax.interpolation` | The braces in `${label}` look like literal text, or `$(…)` loses its delimiter accent. |

Every marked span requires normal typography: no bold, italic, underline, or
extra background fill beyond its declared surface. Typography is part of the
expectation, even when the foreground color is correct. Quotes inside strings
and keys retain the native renderer's behavior unless a case explicitly selects
them.

The three [data fixtures](../../design-system/fixtures/data/) express equivalent
core data with the same service name, booleans, number, escape, and literal words.
They add only the examples needed for language-specific constructs: TOML has no
null literal; YAML has anchors, aliases, tags, and block strings. Separate maps
or tables let the bare-key and quoted-key examples reuse the same name without
creating duplicate entries.

Python and TypeScript reuse the existing [native code
fixtures](../../design-system/fixtures/languages/). Shared scalar and escape cases
apply to those files where their meaning agrees. Code-specific cases distinguish
exit statements from ordinary structure and from the same words inside comments,
strings, and property names. They also compare builtin and user-defined types,
callable names, and the precise boundaries of interpolated expressions. Every
fixture fits within 40 lines and 90 columns; beginning and end anchors establish
that the native capture contains the complete source.

The [Bash](../../design-system/fixtures/languages/retry.sh) and
[Zsh](../../design-system/fixtures/languages/retry.zsh) retry functions share
16 checks. They compare an executable `return` with the same word in a string
and a comment, follow a function from declaration to call, and distinguish a
named parameter such as `${label}` from the boundaries of a command substitution.
The two heredocs contain the same `$delay`. With a quoted delimiter it stays literal
text. With an unquoted delimiter the parameter takes the reference color and
the following word keeps the string color. Run either fixture with `--help` to
observe the shell printing `$delay` in the first body and `100` in the second.
Each dialect adds one parameter-name check drawn from the dotfiles:
`BASH_SOURCE` in `${BASH_SOURCE[0]}` and `label` in Zsh's quoting expansion
`${(q)label}`.

A case excerpt may be shorter than the source line when the line repeats a token
in different roles. For example, `throw new Error("return throw raise")` needs an
excerpt that identifies the statement independently of the string, and `${ms}`
selects the variable independently of the literal `ms` that follows it. The
excerpt and its selected token must each occur exactly once in their context.

The broader [native review contract](../../design-system/native-review-contract.toml)
also has Rust, Go, Ruby, Lua, and Markdown fixtures. Those existing captures
do not automatically give the shared catalog semantic coverage for those
languages. A declared language, an available grammar, and a verified native
application surface are separate dimensions of coverage.

Roles resolve through the selected preset's generated palette. The suite
currently declares Sage; it does not silently impose Sage's distinctions on
other presets. Native cells establish visible color and typography, not the
internal role name: two roles that resolve to the same color cannot be told
apart from pixels alone.

## Running the audit

Run the shared Make target:

```sh
make theme-audit
```

Its default review directory is `.theme-syntax-review`. Override the directory
and the installed Tree-sitter runtime when needed. Build the Codex component and
Charmed workbench once, and supply their paths with the Studio checkout:

```sh
cargo build --locked --manifest-path tools/codex-syntax-capture/Cargo.toml
go -C /path/to/charmed build -mod=readonly -buildvcs=true -o /tmp/charmed-workbench ./cmd/workbench

make theme-audit \
  THEME_REVIEW_DIR=/tmp/sage-syntax-review \
  THEME_TREESITTER_SITE=/path/to/site \
  THEME_STUDIO_ROOT=/path/to/studio \
  THEME_CODEX_CAPTURE_BIN="$PWD/tools/codex-syntax-capture/target/debug/codex-syntax-capture" \
  THEME_CHARMED_BIN=/tmp/charmed-workbench \
  THEME_CHARMED_ROOT=/path/to/charmed
```

The native runner is also available directly:

```sh
uv run --script scripts/test-theme-native.py \
  --profile syntax \
  --review-dir /tmp/sage-syntax-review \
  --treesitter-site /path/to/site \
  --studio-root /path/to/studio \
  --codex-capture-bin "$PWD/tools/codex-syntax-capture/target/debug/codex-syntax-capture" \
  --charmed-bin /tmp/charmed-workbench --charmed-root /path/to/charmed
```

`syntax` is the canonical profile name; `data` remains an alias for existing
callers. The runner uses actual Neovim Tree-sitter, legacy Vim syntax, bat, and
Lumis output. Use the repository's generated theme and installed native tools.
The Tree-sitter site must provide parsers and queries for all seven languages,
including independent Bash and Zsh grammars. A repository query extension does not substitute
for the runtime's base highlight query. A missing tool, grammar, or capture cannot
establish a semantic pass.

The legacy Neovim renderer uses Vim syntax for shell text and the installed
`shfmt` parser to identify Bash and Zsh command positions. A bare call such as
`retry_delay "$@"` gets the function color, and an executable `return` gets the
exit color. The same words passed to `printf` keep their argument styling,
including when they start a continued line. The same rules apply inside Bash
and Zsh Markdown fences. Tree-sitter uses its own shell queries.
The audit records the shfmt version alongside the Neovim version.

While a buffer contains incomplete syntax, or a dialect feature that shfmt
cannot parse, Neovim displays its native Vim syntax colors. One example is
the multi-variable `for` loop in `zsh/zsh-native-prompt.zsh`. The same fallback
applies above 64 KiB of shell source, above 8 MiB of parser output, or after
a three-second parser timeout. Each shell fence in Markdown is parsed separately.

Studio evidence comes from its native code-block and tool-output rendering
components, identified separately as `studio-codeblock` and `studio-tool-output`.
The code-block surface uses `surface`; tool output uses `tool.output.bg`. This
checks each component's emitted presentation and does not claim a full terminal
session was captured. A missing checkout or unavailable component leaves its
results unverified. Studio must have its locked dependencies and supported Bun
runtime available; the runner passes `design-system/generated/pi.json` explicitly.
Each capture retains the exact source/theme hashes, Studio revision and working
tree state, and Highlight.js/Pi versions alongside the native ANSI, grid, and SVG.
For shell code, Studio's component capture also records the language and
grammar used by the renderer. A Zsh fence requests `zsh` and a `.zsh` file read
requests `bash`. Both resolve to Studio's patched Highlight.js Bash grammar.

Codex evidence comes from its production `highlight_code_to_lines` component,
used by the TUI's Markdown code blocks. The [capture package](../../tools/codex-syntax-capture/)
compiles unchanged, checksum-pinned source from the Codex release in
`bootstrap/tools.toml`, with that release's highlighting dependencies. Its native
custom-theme loader reads the generated `sage-midnight.tmTheme`; the adapter
serializes the resulting Ratatui spans into ANSI. The evidence identifies this
as a native component capture, rather than a full Codex terminal session.
Unrelated model-theme and terminal-adaptive fallback paths fail closed.
The runner verifies source hashes, release and dependency versions, source and
theme bytes, and the native component identity. Updating the installation pin
requires updating the captured production source before this gate can pass.

Charmed evidence covers `charmed` for `text.Syntax` and `charmed-codeblock` for
`text.CodeBlock`. Both use the production bundled Sage theme; the audit does not
inject expected colors into Charmed. Code blocks use `surface.raised`, while
source text inherits the terminal's `surface`. JSON source text uses Charmed's
own scanner and is identified as `charmed-json`; the other paths identify Chroma
and its native dependency version. Each capture records its compiled revision
and working-tree state, the exact embedded Sage token source, and native ANSI
rows. The shared audit requires a clean checkout and a clean, matching build:
a dirty flag cannot establish which source edits an older executable contains.
Commit Charmed changes and rebuild the workbench before auditing. A binary whose
revision or theme bindings differ from the supplied checkout is also rejected.

The CLI is strict by default: any nonpassing result exits with status 1. Add
`--report-only` to write the completed audit without making its known semantic
failures the command's exit status. Unexpected configuration errors still exit
nonzero.

Coverage and semantic gates can be required while retaining a report for the
rest of the matrix:

```sh
uv run --script scripts/test-theme-native.py \
  --profile syntax \
  --review-dir /tmp/sage-syntax-review \
  --treesitter-site /path/to/site \
  --studio-root /path/to/studio \
  --codex-capture-bin "$PWD/tools/codex-syntax-capture/target/debug/codex-syntax-capture" \
  --charmed-bin /tmp/charmed-workbench --charmed-root /path/to/charmed \
  --report-only \
  --require-capture studio-codeblock \
  --require-capture studio-tool-output \
  --require-capture codex \
  --require-capture charmed \
  --require-capture charmed-codeblock \
  --require-no-fail neovim-treesitter \
  --require-no-fail neovim-legacy \
  --require-no-fail bat \
  --require-no-fail lumis \
  --require-no-fail studio-codeblock \
  --require-no-fail studio-tool-output \
  --require-no-fail codex \
  --require-no-fail charmed \
  --require-no-fail charmed-codeblock \
  --require-pass neovim-treesitter:json \
  --require-pass neovim-treesitter:python \
  --require-pass neovim-legacy:bash --require-pass neovim-legacy:zsh
```

`--require-capture CONSUMER` rejects missing or unverified native evidence for
that consumer, even in report-only mode. `--require-pass CONSUMER:LANGUAGE`
requires every case in the selected group to pass; missing or empty groups are
rejected. Neither gate hides failures elsewhere in the report.

`--require-no-fail CONSUMER` rejects missing consumers, unverified evidence, and
semantic failures. It accepts a native limitation only when the evaluator has
verified its exact version, documented fallback, background, and typography.
Those results remain **UNSUPPORTED**, not passes. This gate protects corrected
consumers even when a few cases still require a richer native grammar.

## Reading results

| Result | Meaning |
| --- | --- |
| **PASS** | Captured token cells satisfy the expected role and typography. |
| **FAIL** | Captured output contradicts an expectation; a missing adapter mapping remains a failure. |
| **UNSUPPORTED** | An explicit, version-bound native grammar or engine limitation matches this case and its documented fallback. |
| **UNVERIFIED** | Native evidence is unavailable, including consumers whose capture path is not implemented here. |

Machine-readable status values are lowercase. Consumers without a wired native
capture remain declared with an explicit reason for being unverified. Sharing a
theme file, syntax library, or palette with a captured tool is not evidence that
another application's native output conforms.

Native style flags must be present and boolean. Missing style evidence remains
unverified; it is never interpreted as observed normal typography.

CI pins the Studio and Charmed captures to immutable commits and the Codex
component to its installed release. It requires complete native evidence from
Neovim Tree-sitter, legacy Vim, bat, Lumis, Codex, both Studio surfaces, and both
Charmed surfaces. All nine consumers reject failures across all seven languages; only
explicit, observed native limitations are accepted. Every case must pass for Tree-sitter JSON and Python and for legacy Neovim Bash and Zsh. A green job means
the audit completed and its selected gates passed; it does not mean the whole
stylesheet passed. Inspect the case results
before claiming conformance.
The strict CLI remains available as a local acceptance check and as a future CI
gate when the supported matrix passes.

## Native limitations

A limitation is scoped to one consumer, case, language, and native version. It
records the observed native scope, the distinction that scope cannot express,
and the expected fallback role. The canonical case keeps its original semantic
expectation. A changed version or unexpected fallback must not inherit a waiver.
Prerelease and build suffixes remain part of the recorded native version.

The data cases record observed bat 0.26.1 limits: shared boolean scopes in
JSON, TOML, and YAML; JSON's shared boolean/null scope; and quoted YAML keys that
lack a distinct key context. TOML quoted keys and quoted table names carry usable
native context and now map to their semantic roles. Native refinements distinguish
Python booleans and nulls and TypeScript's bare property names without assigning
member styling to punctuation or computed expressions. Neovim and Lumis use
their native queries for the corresponding key, reference, and scalar roles.

The Python and TypeScript cases record these observed **Highlight.js 10.7.3**
limits separately for `studio-codeblock` and `studio-tool-output`. The inspection
used Studio's installed native grammars, and both component captures confirmed
the listed fallbacks.

| Cases | Languages | Native evidence | Fallback |
| --- | --- | --- | --- |
| `escape` | Python, TypeScript | `hljs-string` contains the escape without a separate escape span. | `syntax.string` |
| `interpolation-open`, `interpolation-close` | Python, TypeScript | `hljs-subst` covers both delimiters and the whole embedded expression. | `text` |
| `annotation-name` | Python | `hljs-meta` wraps the decorator expression; nested parameter and literal spans do not isolate the annotation name from punctuation. | `text` |
| `exit-value-type` | Python | `ValueError` has no native scope at the selected constructor call. | `text` |
| `user-type` | Python, TypeScript | `Policy` remains unclassified inside `hljs-params`, alongside variable names and punctuation. | `text` |
| `callable-reference` | Python, TypeScript | The selected `remaining` and `delay` calls have no callable-name scope. | `text` |

These 14 consumer-specific records cover 24 case results at exactly version
10.7.3. They preserve each case's semantic expectation and require the fallback's
foreground, surface background, and normal typography. TypeScript's property
named `return` has a precise `hljs-attr` span and now receives member styling.
Studio's native data grammars also distinguish section names, escapes, YAML nulls,
and reference names from their punctuation. These observations add no limitations
for Studio's data-format cases.

Lumis 0.8.10 and 0.8.11 collapse `boolean.true` and `boolean.false` query captures
to the fixed `boolean` entry in their
[engine's highlight registry](https://github.com/leandrocp/lumis/blob/963b8fe39cc251a7ebc89d9b7472f76f61f1d3c7/crates/lumis-core/src/highlights.rs).
A theme cannot recover the distinction after that collapse. This engine gap is
explicitly accepted for now and tracked in the [upstream bug](https://github.com/leandrocp/lumis/issues/2188).
The five true-literal results are **UNSUPPORTED** only on these exact versions
and only when the observed output matches the documented `syntax.boolean.false`
fallback, surface background, and normal typography. Their canonical expectation
remains `syntax.boolean.true`. The limitation does not apply to other versions
or unexpected fallback output, which remain subject to the Lumis CI gate. Output
that satisfies the canonical expectation passes even while the limitation is
recorded. Reassess these records when upstream preserves the boolean subtypes.

Codex **0.164.0** uses Syntect 5.3.0 and the two-face 0.5.1 grammar bundle. Its
native component capture establishes ten cases where those scopes cannot
express the required distinction. These records retain the canonical roles and
accept only the exact release, observed fallback, background, and typography.

| Cases | Languages | Native evidence | Fallback |
| --- | --- | --- | --- |
| `true` | JSON, TOML, YAML, Python | Each language's boolean or language-constant scope also covers false. | `syntax.boolean.false` |
| `null` | JSON, Python | The null literal shares the boolean scope. | `syntax.boolean.false` |
| `quoted-key` | YAML | The quoted string has no distinct key context. | `syntax.string` |
| `user-type` | Python | The annotation name and a ternary condition operand have identical scope stacks. | `text` |
| `return-exit` | TypeScript | `keyword.control.flow.ts` also covers `await` and `yield`. | `syntax.keyword` |
| `throw-exit` | TypeScript | `keyword.control.trycatch.ts` also covers exception-handler structure. | `syntax.keyword` |

TypeScript's property named `return` has a usable native object-key context and
receives member styling. Its selector excludes punctuation and computed property
expressions. Native controls also demonstrate why coloring generic Python
annotation names as types would incorrectly color ternary conditions. A richer
grammar is needed to distinguish those names without spreading the type role.

Charmed's **Chroma 2.27.0** lexer likewise leaves the Python `Policy` annotation
as a plain `Name` token. Its two surfaces record that one case independently,
retaining the `text` fallback on each surface's own background. The adapter does
not infer type identity from capitalization. Other observed data, escape, tag,
reference, callable, and exit distinctions use native token context and remain
required semantic behavior.

The [coding stylesheet's native boundaries](coding.mdx#native-boundaries) identify
other limitations that need assessment against individual cases. Legacy Vim can
share keyword groups between exits and ordinary names, and Highlight.js's builtin
scope combines functions with types. These documented boundaries do not
automatically waive a new case. Its canonical expectation remains visible until
native observations justify a precise, version-bound limitation and its fallback.

When adding a case, first name the reading task and its counterexample. Add a
small source example, select a unique line and token, then inspect native output.
Do not derive the expected role from an adapter or replace it with today's
observed color. Add a limitation only after examining the native grammar's
scopes and a counterexample that demonstrates the missing distinction.

## Semantic palette matrix

The [semantic matrix](../../design-system/semantic-matrix.toml) partitions syntax, status, prose and interaction roles into seven explicit dimensions, records refinements versus oppositions and aliases, and defines independent foreground, background and marker precedence. `scripts/theme_semantic_matrix.py` validates all Sage palette slots and the named relationship counterexamples during theme compilation. This is a **semantic-policy test**; native captured cells are still needed to prove a renderer's actual highlight priorities and applied colors.

### Rust semantic fixture: actual editor evidence

The native Rust screenshot must demonstrate `#[derive(Debug)]`, a
`#[inline]` helper **at both definition and call**, `return`, `panic!`,
`Ok`, `Err`, `self` and enum/field declarations in one real Neovim +
rust-analyzer buffer. The test compares the final *displayed terminal cells*,
not just the theme's intended color roles.

Two provider-specific semantic gaps require precise handling: rust-analyzer
emits `Debug` as `generic` with the `attribute` modifier (therefore the
`@lsp.typemod.generic.attribute.rust` group uses annotation cyan), and
`Ok`/`Err` are reported as functions although they are built-in enum
alternatives. The Rust Tree-sitter query restricts constructor highlighting
to **call-expression callee positions** with priority above the LSP fallback.
This is intentionally not a global `@lsp.type.function` override and must
not recolor ordinary function calls. The scoped `panic!` macro receives
`syntax.abort` rose, not a diagnostic classification; an ordinary macro keeps
callable cyan. `if`/`else`/`match` use `syntax.branch` blue at an explicitly
higher query priority than coarse rust-analyzer controlFlow tokens. `return`
stays copper. Rust formatting macro interpolation is also an independent
semantic token: in `format!("value={total}")`, the braces use
`syntax.interpolation`, the captured `total` uses
`syntax.variable.reference`, and `value=` remains `syntax.string`.
Escaped `{{total}}` and ordinary strings containing `{total}` must not acquire
interpolation ink. Rust Tree-sitter provides a `string_content` node rather
than individual placeholder nodes, so a format-macro-scoped refinement supplies
byte-exact tokens using editor extmarks. Both classification and final screen
colors are asserted independently. All semantic checks join the Tree-sitter
tree, LSP tokens and final terminal-cell colors using source-to-screen
coordinates.

## Live semantic token coverage

The native syntax fixtures primarily exercise Tree-sitter and legacy syntax.
They do not confirm which semantic tokens an LSP advertises or emits.

Run `make theme-semantic-audit` for a static inventory of the Neovim adapter against the shared taxonomy in
`design-system/semantic-coverage.toml`. The **Terminal design system**
workflow additionally starts pinned versions of rust-analyzer and gopls against
minimal Rust and Go projects, requests full semantic tokens, and attaches the
raw provider legends, decoded token positions, and an audit report.

Coverage states have deliberately different meanings:

- **mapped**: exercised base role is supported by the adapter and matching native LSP extmarks
- **contextual**: modifier-specific overrides (e.g. `namespace+attribute`) were verified per token
- **structural**: broad LSP modifier delegates to a narrower Tree-sitter capture (e.g. branch vs return)
- **neutral**: an exercised modifier is deliberately color-neutral
- **fallback**: provider-specific token type intentionally inherits a precise Tree-sitter or neutral treatment
- **unmapped**: an exercised provider classification has no intentional mapping or neutral policy
- **unexercised**: type/modifier advertised by the server but absent from the fixture, irrespective of mapping
- **ambiguous**: an exercised role's effective native LSP foreground contradicts its expected base or modifier role
- **unverified / unsupported**: server was not captured or semantic tokens were explicitly disabled

Modifiers are inventoried separately; the absence of special styling is not
automatically a defect. Inlays are outside this scope and are preserved.

The gate checks that selected live semantic fixtures decode into the expected
classifications. New provider-specific types are reported, not silently
claimed as covered. The raw JSON includes server legends and versions; it is
not a substitute for on-screen pixel/color verification. The existing native
Tree-sitter screenshot and Python receiver assertions remain separate gates,
preventing an overbroad cross-language member override.

Regenerate the report locally with two captured provider JSON files:

~~~sh
python3 scripts/theme-semantic-coverage.py \
  --capture rust.json --capture go.json --require-fixtures
~~~

Do not edit the generated Neovim palette merely to silence a coverage gap.
Correct the shared semantic expectation or the precise native adapter, then
add a positive sample and a neighboring negative control.

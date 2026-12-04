# Syntax conformance

The syntax audit checks whether the same reading task receives the same semantic
treatment across native renderers. Its first suite covers JSON, TOML, and YAML.
The expected roles are independent of the mappings being checked, so existing
inconsistencies remain visible as failures.

This implements the [coding stylesheet's](coding.mdx) semantic-consistency,
minimal-scope, and restrained-typography rules. It does not measure reading speed
or establish a usability benefit.

## Shared expectations

[syntax-cases.toml](../../design-system/syntax-cases.toml) defines the cases,
native consumers, fixtures, and narrow capability limits. Each case names a
reading task and an existing semantic role. Its examples select one exact token
on one unique source line in each applicable language. The same case is evaluated
for every declared consumer; missing captures remain visible.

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

Every marked span requires normal typography: no bold, italic, underline, or
extra background fill. Typography is part of the expectation, even when the
foreground color is correct. Quotes inside strings and keys retain the native
renderer's behavior unless a case explicitly selects them.

The three [fixtures](../../design-system/fixtures/data/) express equivalent core
data with the same service name, booleans, number, escape, and literal words.
They add only the examples needed for language-specific constructs: TOML has no
null literal; YAML has anchors, aliases, tags, and block strings. Separate maps
or tables let the bare-key and quoted-key examples reuse the same name without
creating duplicate entries. Unique beginning and end fields establish that the
native capture contains the fixture. Each file fits within 40 lines and 90
columns.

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
and the installed Tree-sitter runtime when needed:

```sh
make theme-audit \
  THEME_REVIEW_DIR=/tmp/sage-data-review \
  THEME_TREESITTER_SITE=/path/to/site
```

The native runner is also available directly:

```sh
uv run --script scripts/test-theme-native.py \
  --profile data \
  --review-dir /tmp/sage-data-review \
  --treesitter-site /path/to/site
```

The runner uses actual Neovim Tree-sitter, legacy Vim syntax, bat, and Lumis
output. Use the repository's generated theme and installed native tools. The
Tree-sitter site must provide the JSON, TOML, and YAML parsers and queries. A
repository query extension does not substitute for the runtime's base highlight
query. A missing tool, grammar, or capture cannot establish a semantic pass.

The CLI is strict by default: any nonpassing result exits with status 1. Add
`--report-only` to write the completed audit without making its known semantic
failures the command's exit status. Unexpected configuration errors still exit
nonzero.

## Reading results

| Result | Meaning |
| --- | --- |
| **PASS** | Captured token cells satisfy the expected role and typography. |
| **FAIL** | Captured output contradicts an expectation; a missing adapter mapping remains a failure. |
| **UNSUPPORTED** | An explicit, version-bound native grammar limitation matches this case and its documented fallback. |
| **UNVERIFIED** | Native evidence is unavailable, including consumers whose capture path is not implemented here. |

Machine-readable status values are lowercase. Codex, Studio, and Charmed are
declared consumers with an explicit reason for remaining unverified. Sharing a
theme file, syntax library, or palette with a captured tool is not evidence that
another application's native output conforms.

Native style flags must be present and boolean. Missing style evidence remains
unverified; it is never interpreted as observed normal typography.

CI runs in report-only mode and publishes the audit so that existing failures
remain reviewable while the detector is introduced. A green report-only job
means the audit completed; it does not mean the stylesheet passed. Inspect the
case results before claiming conformance. The strict CLI remains available as a
local acceptance check and as a future CI gate when the supported matrix passes.

## Native limitations

A limitation is scoped to one consumer, case, language, and native version. It
records the observed native scope, the distinction that scope cannot express,
and the expected fallback role. The canonical case keeps its original semantic
expectation. A changed version or unexpected fallback must not inherit a waiver.
Prerelease and build suffixes remain part of the recorded native version.

The first suite records only observed bat 0.26.1 limits: shared boolean scopes in
JSON, TOML, and YAML; JSON's shared boolean/null scope; and quoted YAML keys that
lack a distinct key context. TOML quoted keys and quoted table names do carry
usable native context, so missing mappings for those examples remain failures.
Missing YAML refinements in Neovim or Lumis are also failures, not capability
limits.

When adding a case, first name the reading task and its counterexample. Add a
small source example, select a unique line and token, then inspect native output.
Do not derive the expected role from an adapter or replace it with today's
observed color. Add a limitation only after examining the native grammar's
scopes and a counterexample that demonstrates the missing distinction.

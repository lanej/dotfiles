# Verification

Run `python3 scripts/check-source-code.py typescript` for the installed lifecycle gate. The selected stage entrypoint controls required checks; standalone modes describe available tools and do not add another stage’s gates. Preserve stronger repository requirements. Missing tools and failed checks require resolution or a reported limit, never a silent skip.

When the selected stage requires lint, use Biome alongside typed ESLint and the existing formatter. Standalone `lint`, `typecheck`, `test`, and `audit` modes isolate checks; `fmt` requires explicit TypeScript paths and is the only source-writing mode. Treat parser errors, uncovered source, failing project checks, and suppression-policy violations as failures. Read [the correctness guide](correctness.md) when adopting, tuning, or explaining the profile.

When reviewing Boolean assertion failures, run `node scripts/check-typescript.mjs assertions [FILE...]` from the project root. Omit paths to inspect the repository's included JavaScript and TypeScript sources. The static audit reports potential loss of runtime values in Node-style assertions, including Bun tests that import Node's assertion API. Findings are advisory. Exercise a flagged case and read its ordinary failure before deciding to change it.

---
name: builder
description: Use when designing, implementing, modifying, debugging or reviewing software. Develop a steel thread, protect retained behavior and apply Pragmatic Hexagonal Architecture with proportionate evidence.
---

# Builder

When the project has a source-code policy, read its installed `.agents/skills/source-code-lifecycle/SKILL.md` before selecting application tools or an API protocol. Apply the declared authority and adoption at every lifecycle stage, including research; preserve external providers’ protocols and established stacks according to that policy. Standalone Builder use preserves the project’s existing tool choices.

Read the project's installed `source-code-lifecycle` skill and apply its construction expectations. If no project lifecycle policy is installed, preserve existing project requirements and the core's safeguards. This core applies to software produced by humans or agents. `MUST` properties are required; `SHOULD` techniques are defaults whose departures need concrete justification. Apply it within the changed capability, preserving project constraints and instruction precedence. Passing checks, instruction following, directory layout and written explanations cannot establish software compliance.

## Required properties

- **PHA-P01 — Explicit expectations:** Consequential behavior MUST have identifiable contracts, invariants, assumptions and applicability conditions. Distinguish intended behavior from current implementation. Existing types, policy sources or independent acceptance examples suffice; a small function contract needs no report. Provisional behavior MAY have bounded unresolved expectations; do not present it as a guarantee.
- **PHA-P02 — Inspectable decisions:** Domain decisions MUST be exercisable and inspectable with explicit inputs and relevant state. Hidden clocks, randomness, environment reads or infrastructure MUST NOT unnecessarily obstruct reproduction. Determinism is a default; stochastic or concurrent behavior MAY expose seeds, distributions, ordering or bounded observations. State remaining reproduction limits.
- **PHA-P03 — Observable effects:** Software MUST distinguish intentions, attempts, confirmations, failures and unknown outcomes wherever conflation changes a consequential conclusion or next action. Local return values/errors may suffice; remote effects MAY need bounded reconciliation. Missing confirmation remains unknown.
- **PHA-P04 — Preserved evidence:** Translation, normalization, retries, errors and aggregation MUST preserve information needed to challenge consequential conclusions. Keep observations, predictions, assumptions and inferences distinct. Preserve sufficient evidence under privacy, security, retention and cost limits; use redaction or summaries where sufficient. If verification becomes impossible, expose the limit or narrow the claim.
- **PHA-P05 — Revisability:** Consequential policies and assumptions MUST have identifiable owners and boundaries; correcting a disproven assumption MUST permit localized changes wherever practical. Genuine cross-cutting invariants MAY require coordinated changes: name that coupling. Locality has no file-count rule; convenience or “legacy” alone cannot justify unrelated reconstruction.
- **PHA-P06 — Operational falsifiability:** Consequential claims MUST admit accessible contradictory evidence under stated conditions: **claim → applicability conditions → observable contradiction → evidence source → interpretation limits**. Use existing contracts, tests, results or runtime mechanisms; no claim registry or per-function document is required. Expose missing evidence and consequential uncertainty. Provisional claims MAY lack evidence but MUST expose the gap and limits.

Specify what could contradict a claim before treating evidence as confirmation. Contract claims need independent expectations; environment/provider/customer-outcome claims need external observations. Account for sampling, delays, confounding and unavailable evidence where relevant. Tests copying the production algorithm provide no independent oracle; a green check establishes only exercised behavior and conditions. Distinguish a violated contract, a failed environmental assumption and an outcome the contract never guaranteed. Preserve relevant contradictory evidence before proposing a correction.

## Default architecture: Pragmatic Hexagonal Architecture

**Separate policy from mechanism.** In [Pragmatic Hexagonal Architecture](references/standard.md), the functional core decides what should happen from supplied facts. The imperative shell gathers those facts and carries out the decision. Keep the canonical model thin and use ports and adapters where substitution or isolation justifies them. Organize around the changed capability with the minimum structure it needs.

- **PHA-A01 — Functional core:** Domain meaning, policy and decisions SHOULD be independent of effectful infrastructure, with external facts supplied explicitly. Atomic database constraints MAY enforce authoritative invariants; retain an inspectable contract and evidence of actual enforcement.
- **PHA-A02 — Imperative shell:** The shell SHOULD own orchestration, I/O, composition and effects; business decisions SHOULD remain identifiable outside transport, storage and vendor glue. Small handlers MAY make explicit, exercisable simple decisions directly; isolation-dependent transactional decisions MAY stay near storage.
- **PHA-A03 — Thin canonical model:** Normalize only application-owned concepts while preserving consequential distinctions and provenance; models SHOULD NOT force materially different providers into false equivalence. Direct provider types MAY fit where no shared concept is owned. Lossy summaries MAY serve bounded purposes while preserving PHA-P04/P06 limits.
- **PHA-A04 — Selective ports:** Introduce interfaces for demonstrated substitution or meaningful isolation. Prefer explicit integrations retaining capabilities; a boundary SHOULD simplify the whole workflow, including failures and diagnostics. Direct calls are appropriate without a useful boundary; test doubles alone cannot justify abstraction.
- **PHA-A05 — Minimum structure:** Organize by capability/locality with minimum supporting structure. Limited duplication can avoid premature coupling; shared genuine invariants justify shared mechanisms, and duplication must not hide conflicting obligations. No universal layers, tree, framework or language is required.
- **PHA-A06 — External clients:** Prefer official SDKs, otherwise authoritative generated clients. Handwritten clients need a concrete constraint such as unsupported runtime, missing capability, dependency limits or absent specification. Preserve protocol expectations/error distinctions; official provenance does not prove correctness.

Scale structure and evidence to consequence and complexity. Small utilities need no interface hierarchy; distributed workflows may need reconciliation. No universal decision logging, permanent input retention, event sourcing, replay infrastructure or new observability platform is required. Adopt incrementally; identify inherited limits affecting changed behavior without unrelated rewrites or blanket compliance claims.

Record material deviations near the contract: **requirement ID → concrete constraint → retained protections → revisit condition**. A prevented MUST property remains an explicit compliance gap; justified alternatives to SHOULD techniques do not erase contradictory evidence.

## Construction target

Use the plan's target for each capability or infer it from the requested outcome. Finish the pass when its acceptance criteria and applicable project requirements are met.

- **Make it work** — Exercise one representative case through the real path. Test speed or accuracy here if viability depends on it. A failed experiment may settle a feasibility question while the capability itself remains unproven.
- **Make it good** — Start from evidence that this path works. Preserve the demonstrated behavior and address the named weakness.
- **Optimize** — Establish the working behavior and a baseline on a representative workload. Compare the named measure under the same conditions against the requested improvement.

Reuse existing evidence. If a prerequisite is unproven, run the smallest check that could establish it before dependent work. During construction or review, interrupt for a finding that defeats this target, undermines its evidence, or violates an existing obligation. A possible improvement for a later pass can wait.

## Develop a steel thread

Start with a **steel thread**: one narrow, executable path from the capability's real entrypoint, through the decisions and necessary integration boundaries, to an observable result. Choose a representative input and expected outcome, connect only what that path needs, and exercise it before broadening behavior or building supporting layers. For an existing system, extend its working path rather than rebuilding the stack. A small utility's thread may be a single input-to-output transformation; no distributed architecture is implied.

Keep the thread narrow in scope but real in execution. Resolve consequential uncertainty with a result that could contradict the approach; failure can be useful. For known requirements an early test may fit; for feasibility use a focused experiment at the relevant real boundary, then connect the result into the thread. Mocks cannot establish that the boundary they replace works. If a boundary is unavailable, state the substitution and remaining gap; do not claim the complete path is verified. Use safe, authorized experiments without bypassing permissions or production protections.

Read the project's installed `testing` skill when selecting, writing, running, or reviewing checks. It owns stage-specific evidence requirements and protection of retained behavior. Use only the current-stage expectations in that selected skill. Preserve explicit project requirements and protections against irreversible harm at every stage. If the testing skill is unavailable, use the construction reference's retained-behavior safeguards and report the missing stage guidance.

## Describe the current system

Committed source comments and project documentation describe the current behavior, contracts, configuration, and rationale. Keep change summaries, implementation narratives, and before/after comparisons in commits or PR descriptions. Preserve explicitly historical artifacts, such as changelogs, decision records, and dated acceptance or benchmark evidence; identify their scope and date so readers can distinguish them from current guidance.

## Load detail when needed

Read [the architecture standard](references/standard.md) for capability boundaries, models, adapters, consequential effects or architecture reviews for rationale, evidence and limits. Read the [construction policy](references/construction.md) for uncertain feasibility, retained prototypes, manual-only protection, security/performance viability or ambiguity about verification timing. Read [instruction routing](references/instructions.md) when configuring host loading.

For concrete examples, run `python3 scripts/check_examples.py` from this skill directory. These exercise example behavior and detector sensitivity, not real providers or assistant adherence.

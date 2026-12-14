---
name: verify
description: Evaluate execution evidence against a saved Socrates specification and its validation contract. Use when asked to verify a Socrates result or during shape's final verification, not for unrelated routine checks.
---

# Specification verification

Verification remains independently invocable, but Socrates can perform it internally for authorized work. Do not demand a separate `/verify` command solely to complete an active Socrates workflow.

Read [the shared evidence and session contract](../socrates/references/dialogue.txt) and [the linked-document contract](../socrates/references/documents.md). Resolve the explicitly supplied spec/session or the bound session without starting its interview. For an execution artifact, require its explicit session/version reference; ask when that association is ambiguous rather than choosing the newest nearby spec.

Read the entire declared specification and approved planning sets, decision record, relevant critique dispositions, and execution evidence. Record the specification version, approved plan revision when known, reviewed set, and exact artifact or commit being verified. Check their association using the document contract; an unchanged index cannot establish approval of modified supporting files. Old plans, reviews, or results establish only the version and content they covered. Where legacy records lack a plan revision, use them only when the association can be established from the evidence. Do not migrate or rewrite the spec during verification.

Evaluate:

- Every requirement's observable acceptance criterion: passed, failed, or unverifiable, under its titled heading with a named link to the canonical requirement, evidence, and its limits.
- Regression boundaries and defined failure signals, distinguishing checks actually run from checks merely proposed.
- Promised in-progress feedback and task-level checks: distinguish a missing design, a skipped check, and a failed check. Report task completion separately from gate readiness; completing an evaluation does not make a failed or unknown acceptance outcome pass. Apply the equivalent recorded contract for writing/analysis rather than inventing software tests.
- Preserved decisions, authority boundaries, review requirements, critique dispositions, and any consequential drift. Accepted uncertainty requires recorded user acceptance, its implications, and the promised check. A future check cannot prove a present outcome.
- False-positive risks: apparent success that violates intent, weak metrics, missing evidence, and unaddressed contradictions.

Classify the overall result:

| Result | Meaning |
|---|---|
| `VERIFIED` | All applicable required criteria have confirming evidence and no unresolved blocking contradiction or defined failure remains. |
| `PARTIALLY VERIFIED` | Some criteria have confirming evidence, others remain unverifiable, and no defined failure is established. |
| `UNVERIFIABLE` | Available evidence cannot establish the required acceptance outcomes. |
| `FAILED` | Evidence establishes a violated acceptance criterion, authority boundary, blocking decision, or defined failure signal. |

Write `verification.md` beside the spec, preserving an existing report under a unique timestamped `history/` path using the document contract's archive rules. Include the specification version and plan revision when available, verified target, classification, per-criterion evidence, regression results, feedback usage, decisions/readiness, failure signals, false-positive risks, and residual uncertainty as applicable. Use the named requirement sections for detailed results rather than a narrative table. Distinguish local checks, hosted CI, delivery, and live acceptance when relevant. Set the spec to `Verified` only when the evidence matches the current specification and applicable approved plan, the result earns `VERIFIED`, and writes are permitted. Preserve its frozen decisions. Other results do not advance lifecycle state.

Record the classification and a link to `verification.md` in `progress.md` when the report covers the active spec and plan. Keep current execution state there rather than duplicating it in requirements or task files; the verification report records evidence for its stated revision. For incomplete verification, keep the next required check or blocker visible.

Missing evidence is unknown, not success. Do not redefine success, weaken requirements, manufacture acceptance, or reopen settled questions just to fill the report. State unavailable review or execution capabilities. When writes are restricted, return findings inline and identify unsaved artifacts.

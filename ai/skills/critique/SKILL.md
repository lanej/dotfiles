---
name: critique
description: Adversarially review a Socrates specification for ambiguity, missing authority, and weak acceptance evidence. Use when explicitly asked to critique a specification or during the shape workflow.
---

# Specification critique

Internal adversarial review capability and explicit legacy endpoint. Socrates invokes it when useful; the operator need not run `/critique` as the next phase.

Read [the shared evidence and session contract](../socrates/references/dialogue.txt) and [the linked-document contract](../socrates/references/documents.md). Resolve the supplied spec path/session directory, or use the contract's resolver without starting its interview or migrating the spec. Read the entire declared specification set and existing critique/reconciliation records. Missing required content is an evidence gap, not permission to infer its requirements.

Run two independent fresh-context critics, with no inherited conversation history. Give each the complete relevant linked specification set and the shared evidence/readiness and document contracts, including the contents of linked requirements, decisions, designs, and validation rules rather than the index alone. Ask for findings inline; the parent owns the saved report. Critics must not edit the spec or dispatch further agents.

- **Literal executor:** identify undefined terms, contradictory requirements, unclear ownership, missing interfaces, undelegated choices, and ambiguous execution boundaries.
- **Verification critic:** identify requirements without normative MUST/MUST NOT or explicit bounds, acceptance criteria with no observable failing case, regression gaps, missing failure signals, false positives/negatives, and unsupported uncertainty acceptance. Check that the feedback signal can actually reject a violation.

Use the host's available agent tools. If independent dispatch is unavailable, perform a clearly labeled inline review, state that independence is unverified, and do not report two independent passes. A required independent-review gate remains unmet until it can be completed.

Write findings beside the spec as `critique.md`, preserving a prior report under a unique timestamped `history/` path using the document contract's archive rules. Record the exact specification version and reviewed set. Organize critical/major/minor findings, false-positive/negative risks, validation weaknesses, and recommended revisions only where useful.

Give each finding a stable, titled heading such as `F1 - Define release authority`, named links to the affected requirement or decision, evidence, consequence, and concrete proposed correction. Retain an ID for an unchanged finding and never recycle it. Existing dispositions are not new blockers without a changed evidence/requirement trigger. For legacy unnumbered findings, use the shared contract's path/heading/excerpt identity without rewriting the old record.

Flag decisions that only report "the user selected" an option, masquerade observations or tasks as choices, or duplicate Rn obligations. Requirements and decisions are peer records with distinct responsibilities.

Critique is advisory and read-only toward the specification. Do not rewrite intent, weaken requirements, approve a plan, or silently migrate legacy sessions. Reconciliation belongs to `specify`/`socrates`, which record pending, accepted, rejected, or deferred dispositions in the specification. Accepted means actually incorporated. If writes are restricted, return the report inline and state that persistence is pending.

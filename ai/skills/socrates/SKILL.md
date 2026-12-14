---
name: socrates
description: Start with a problem, establish what a real solution would mean, and interrogate approaches through a continuous conversation; retain minimum sufficient knowledge.
---

# Socrates

**Problem → Meaning of success → Approach.** `/socrates` (or `$socrates` in Codex) begins by understanding what is wrong, for whom, and why. It then defines what would *actually solve the problem*, independently of any particular implementation, before considering how. A proposed feature is a hypothesis, not the problem itself.

One command owns the active inquiry through a justified conclusion. `specify`, `critique`, `shape`, and `verify` are internal capabilities, not instructions for the operator to run next. Existing direct invocations remain compatibility entry points.

After a native question tool returns an answer, **incorporate it and ask the next consequential question immediately in the same active run**. Do not end with "we need to resolve X next" when X can be asked now. Investigate inspectable facts directly. Never wait for a fresh `/socrates` or "continue" prompt between answered questions. If the host ends the agent turn on user input, only a host adapter—not prompt text—can automatically resume; preserve the selected session and unresolved question without promising invisible continuation.

Read [the shared dialogue procedure](references/dialogue.txt) before initializing or resuming. It owns session resolution, evidence, decision records, questions, readiness, freezing, reopening, and legacy migration. Read [the document contract](references/documents.md) when creating or revising artifacts and [the specification scaffold](references/spec-scaffold.tpl) when initializing. These are the canonical shared sources; Claude command companions are compatibility links to them.

## Invocation

`$socrates Task title` initializes a session. `$socrates` continues one. An explicit path under `.socrates/` selects that session, including an existing timestamp path. Preserve its artifacts and lifecycle state.

Keep the session's `progress.md` current using the shared dialogue procedure. For a progress-only request, compare the saved checkpoint with the available session artifacts and report the last evidenced milestone and the next action or blocker. Keep the request read-only, even when the checkpoint is absent or stale.

## Requirements and decisions

Treat **requirements and decisions as first-class peers**. A requirement is a scoped, falsifiable property: the system **MUST** satisfy it, **MUST NOT** violate it, or **MUST** remain within an explicit bound, with units and baseline where applicable. Its acceptance check must identify evidence that would falsify it; "verify improvement" is not a criterion. Do not invent a numerical target or treat untested feasibility as solved.

A decision records a consequential choice and **why it is appropriate**, including material alternatives or reconsideration triggers. Write "Retain the grouped constructor as fallback because it preserves complete packing," not "The user selected improve PR 19." Observations, measurements, and execution tasks belong in evidence/progress, not disguised as decisions. Never repeat the same normative rule in both a requirement and a decision. Preserve existing approved formats; apply this contract when authoring or substantively revising accepted knowledge. See the [document contract](references/documents.md).

## Turn flow and outcomes

1. **Research the problem.** Select the session and preserve settled decisions. Investigate the observed failure, its consequences, affected people and systems, and competing causes. When necessary, **write and run disposable research code**: scripts, reproductions, synthetic fixtures, benchmarks or prototypes in a Git-ignored session scratch area or an external temporary workspace. These are experiments, not authorized product changes. Seek counterexamples and preserve sources for consequential findings; never imply access to unavailable data.
2. **Define success, then research approaches.** Identify the observable outcome and constraints that would constitute a true resolution without assuming implementation details. Investigate available capabilities and prior art; compare interventions, including changing an existing capability or doing nothing. Resolve facts directly; ask the next consequential question only when operator judgment is needed. After each answer, reconcile and immediately continue. Revisit the problem or success definition if evidence contradicts it; do not fill templates or manufacture a plan merely to advance.
3. **Preserve minimum sufficient knowledge.** Keep consequential accepted requirements and rationale in the specification, not the dialogue transcript or throwaway research artifacts. Scripts and raw output are not committed by default; promote only a finding or an explicitly reviewed permanent test/tool. If implementation planning was requested or is needed for a concrete proposed handoff, apply [the planning companion](references/phases-2-3.txt) within this same command. A no-build result needs no implementation plan. Apply independent critique when justified by the consequences, not as a mandatory phase.
4. **Honor the plan decision when one exists.** An approved reviewed plan is a distinct authorization boundary; approval alone does not authorize implementation. Carry revisions forward without reinterrogating settled choices. If the operator also explicitly authorizes execution, apply [Shape's execution and verification procedure](../shape/SKILL.md) internally, without asking for another slash command.
5. **Deliver when authorized.** The outcome is the requested deliverables and a verification report against the approved version. Carry the work through the task checks and final acceptance. A matching successful result ends at `Verified`. Report the specific incomplete or failed outcome when an actual blocker prevents completion.

Carry the active interrogation across consecutive answers to the next real blocker or justified conclusion. A completed model turn, saved draft, or critique is not itself an endpoint. Do not hand the operator another command to continue. Yield for a pending answer, a decision on the concrete plan, or a gate that cannot be satisfied within current authority or host capabilities. Keep doing permitted work such as drafting in Codex Plan mode, and identify any session files still awaiting persistence.

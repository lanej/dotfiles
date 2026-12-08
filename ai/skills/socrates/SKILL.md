---
name: socrates
description: Run an active interrogation of consequential premises and decisions, producing minimum sufficient accepted knowledge and optional planning or execution handoffs.
---

# Socrates

**One command, one active interrogation.** `/socrates` (or `$socrates` in Codex) owns discovery through a justified conclusion. `specify`, `critique`, `shape`, and `verify` are internal capabilities, not instructions for the operator to run next. Existing direct invocations remain compatibility entry points.

After a native question tool returns an answer, **incorporate it and ask the next consequential question immediately in the same active run**. Do not end with "we need to resolve X next" when X can be asked now. Investigate inspectable facts directly. Never wait for a fresh `/socrates` or "continue" prompt between answered questions. If the host ends the agent turn on user input, only a host adapter—not prompt text—can automatically resume; preserve the selected session and unresolved question without promising invisible continuation.

Read [the shared dialogue procedure](references/dialogue.txt) before initializing or resuming. It owns session resolution, evidence, decision records, questions, readiness, freezing, reopening, and legacy migration. Read [the document contract](references/documents.md) when creating or revising artifacts and [the specification scaffold](references/spec-scaffold.tpl) when initializing. These are the canonical shared sources; Claude command companions are compatibility links to them.

## Invocation

`$socrates Task title` initializes a session. `$socrates` continues one. An explicit path under `.socrates/` selects that session, including an existing timestamp path. Preserve its artifacts and lifecycle state.

Keep the session's `progress.md` current using the shared dialogue procedure. For a progress-only request, compare the saved checkpoint with the available session artifacts and report the last evidenced milestone and the next action or blocker. Keep the request read-only, even when the checkpoint is absent or stale.

## Turn flow and outcomes

1. **Open the session.** The outcome is a selected session with a draft or saved specification that captures the goal, constraints, and observable success criteria. Resolve the path with the shared procedure and carry forward settled decisions. Preserve a supported `Planned`, `Executing`, or `Verified` state unless new evidence or changed scope requires reopening.
2. **Resolve consequential decisions.** Investigate directly; when operator judgment is needed, ask the next question through the native tool. Incorporate each answer, reconcile affected requirements, and immediately ask the next important question. When sufficiently understood, conclude with a justified direction, a rejected proposal, a bounded deferral, or an accepted `Validated` specification. Do not manufacture a plan or another question solely to finish a template.
3. **Preserve minimum sufficient knowledge.** Keep consequential accepted requirements and rationale in the specification, not the dialogue transcript. If implementation planning was requested or is needed for a concrete proposed handoff, apply [the planning companion](references/phases-2-3.txt) within this same command. A no-build result needs no implementation plan. Apply independent critique when justified by the consequences, not as a mandatory phase.
4. **Honor the plan decision when one exists.** An approved reviewed plan is a distinct authorization boundary; approval alone does not authorize implementation. Carry revisions forward without reinterrogating settled choices. If the operator also explicitly authorizes execution, apply [Shape's execution and verification procedure](../shape/SKILL.md) internally, without asking for another slash command.
5. **Deliver when authorized.** The outcome is the requested deliverables and a verification report against the approved version. Carry the work through the task checks and final acceptance. A matching successful result ends at `Verified`. Report the specific incomplete or failed outcome when an actual blocker prevents completion.

Carry the active interrogation across consecutive answers to the next real blocker or justified conclusion. A completed model turn, saved draft, or critique is not itself an endpoint. Do not hand the operator another command to continue. Yield for a pending answer, a decision on the concrete plan, or a gate that cannot be satisfied within current authority or host capabilities. Keep doing permitted work such as drafting in Codex Plan mode, and identify any session files still awaiting persistence.

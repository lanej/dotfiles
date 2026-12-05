# Harbor Analytics forecast delivery plan

Status: Draft awaiting independent review
Specification Version: v1
Plan Revision: p1
Document Format: linked-v1
Approval: Not granted
Execution authorization: Planning artifacts only

**Outcome: make it work.** Deliver one complete daily forecast through the dashboard and one complete monthly forecast through the warehouse projection, with evidence that initial activation and rollback preserve one coherent release. Preserve the current dashboard until both replacements qualify.

## Decisions and blockers

**The monthly evidence wait can block the entire launch.** **Decided:** the user accepts approximately 23 months plus finalization lag if historical source vintages cannot support the required monthly evaluation. Historical availability is **unknown**. [T2 - Establish eligible evaluation evidence](tasks/T2-evidence-inventory.md) may finish with an insufficient-evidence report; that is useful completed work and leaves release blocked. There is no earlier launch commitment.

**Metric meaning must be established before model evaluation.** **Observed:** the supplied dictionary identifies four fields but does not settle late corrections or voids. [T1 - Establish metric and system contracts](tasks/T1-contracts.md) resolves the authoritative business definition and identifies its owner. A disagreement stops evaluation; it does not license a simpler metric. Source completeness is also a publication prerequisite.

**Review would accept these proposed implementation choices:** immutable one-grain issues; a release containing two issue references; a transactional selection with a monotonic generation; stable operation identities; compatibility readers that pin one selection; and the concrete evaluation recipe. The [data and reader design](design/data-and-readers.md), [publication protocol](design/publication.md), and [evaluation protocol](design/evaluation.md) make those choices reviewable. **Assumed:** the target infrastructure can provide the required atomic operation; inspect it before depending on that mechanism. Provider failure means revising the mechanism, not relaxing consistency.

**The release and evaluation constraints are already settled.** **Decided:** use the stated daily and monthly horizons, shared purchased-label meaning, frozen evaluation, the declared score/coverage contract, joint initial activation, preserved opposite-grain selection, and fenced rollback. These are the [specification](spec.md), not options to trade away during implementation.

**Current authority permits this planning set only.** Independent review follows this draft; no reviewer was dispatched. User approval and explicit execution authorization remain absent. Model-neutral staging can proceed after implementation is authorized while evaluation is pending; neither that work nor a completed investigation authorizes deployment or activation. Those later actions retain their explicit authority boundaries.

**The next useful evidence is small and concrete.** Inspect one label's correction/void history against the authoritative metric, one historical origin's vintage provenance, the actual daily reader contract, and the platform's conditional transaction primitive. These checks determine whether model evaluation and publication work can proceed without assuming an existing path works.

## Design

**Keep the output model independent of release control.** [Data and readers](design/data-and-readers.md) shows the supplied timestamp/integer view, proposed immutable schema, identity/cardinality diagram, representative horizon values, and concrete reader exchanges. The existing dashboard layout stays unchanged. The proposed median-to-integer adapter must be reconciled with the actual existing contract before cutover.

**Centralize selection and recovery.** [Publication](design/publication.md) shows the component boundaries, exact activation/update/rollback operations, meaningful errors, and a branching flow for commit, conflict, lost responses, and rollback. Restoring an earlier pair advances the generation, so older work cannot regain publication authority. Rolling back the first activation restores legacy dashboard mode and no active monthly release together.

**Separate evidence collection from qualification.** The specification-owned [evaluation protocol](design/evaluation.md) defines origin eligibility, leakage controls, candidate/baseline models, weighted interval scoring, coverage, selection, and the prospective fallback. No historical vintage, score, or successful real run is claimed. If either grain lacks a passing selection, the joint release stays closed.

## Work dependencies

1. [T1 - Establish metric and system contracts](tasks/T1-contracts.md) and [T2 - Establish eligible evaluation evidence](tasks/T2-evidence-inventory.md) begin with contract and metadata discovery. Physical vintage inventory can run beside metric resolution; final eligibility depends on resolved meaning and finalization.
2. [T4 - Stage and validate immutable issues](tasks/T4-issue-staging.md) can build model-neutral local fixtures independently. Binding it to real source data requires the source and access outcomes from [T1 - Establish metric and system contracts](tasks/T1-contracts.md).
3. [T3 - Evaluate and select each grain](tasks/T3-model-evaluation.md) requires resolved metric semantics and eligible evidence. A completed investigation reporting insufficient evidence does not satisfy that prerequisite. This track may remain pending through the accepted evidence wait.
4. [T5 - Implement atomic selection and rollback](tasks/T5-release-coordinator.md) follows fixture issue validation and proof of the selected provider primitive. [T6 - Bind readers and scheduled producers](tasks/T6-readers-scheduler.md) follows the issue and coordinator contracts, plus inspected real reader/access contracts. Both remain independent of model qualification when using clearly labeled staging data.
5. [T7 - Exercise the complete staged path](tasks/T7-staged-acceptance.md) integrates producer, selection, reader, and failure fixtures. Passing this task establishes only the tested staged behavior.
6. [T8 - Activate and verify the real reader path](tasks/T8-real-activation.md) requires passing per-grain evaluation, complete current sources, passing staged acceptance, authorized infrastructure deployment, and explicit production activation authority. It records natural scheduled delivery and coherent real activation/rollback evidence.

**Parallelize discovery and model-neutral staging; serialize shared control state.** Use distinct staging issue IDs for independent work. Keep coordinator schema changes, active-selection writes, and activation/rollback in one ordered stream. Concurrent publishers are exercised deliberately in the coordinator checks, never by allowing independent implementation work to race against the same active selection.

## Execution handoff

**Draft only:** this is specification v1, plan p1. There is no reviewed snapshot or approval evidence yet. Independent review must inspect the complete set below and resolve findings before execution is offered. A subsequent approved revision must retain its exact reviewed snapshot; compare all indexed planning files before running it.

**Working location:** `/path/to/project`. The permanent session is `/path/to/project/.socrates/20261203-harbor-forecast/`. The original timestamp directory remains an alias.

**Required inputs:** the supplied brief, the complete indexed set, and later authorized access to the actual source dictionary/query, historical-vintage metadata, warehouse/scheduler contracts, dashboard callers, and owners. These real-system inputs have not been accessed. Do not infer access or deployment permission from a tool's availability.

**Run checks in task order:** use each task's first useful check and completion criteria, then the requirement-linked final acceptance. Record exact fixture/run/query references, observed outcomes and limits in `progress.md`; create `verification.md` when acceptance evidence actually exists. Preserve failed and insufficient outcomes, keep dependent release work blocked, and continue independent authorized staging. Do not turn unknown observations into a passing gate.

**Conditional later invocation:** after the matching complete set has passed required review, been approved, and received explicit execution authority, use:

```text
$shape Execute and verify spec v1, approved plan p1, in /path/to/project/.socrates/20261203-harbor-forecast/. Respect the recorded deployment and production activation authority boundaries.
```

This instruction is prepared for a later handoff; it grants no authority now. If review changes the specification or plan, update the identifiers and preserve the prior complete set before handing off.

## Documents

**Specification:** [spec.md](spec.md), its complete [requirement index](spec.md#requirements), and the specification-owned [evaluation protocol](design/evaluation.md).

**Tasks:** the [Work dependencies](#work-dependencies) section links every task in this revision.

**Design:** [data and reader contracts](design/data-and-readers.md), [publication architecture and flow](design/publication.md), and [evaluation protocol](design/evaluation.md).

**Source and current state:** [supplied user brief](evidence/user-brief.md) and [progress record](progress.md). No independent review or runtime verification document exists yet. Mermaid sources use dark node styles; their rendered appearance has not been checked.

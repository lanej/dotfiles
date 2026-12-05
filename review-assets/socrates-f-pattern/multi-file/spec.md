# Harbor Analytics forecast delivery

Status: Validated
Specification Version: v1
Frozen: true
Type: Engineering and Research/Analysis
Readiness Contract: evidence-v1
Document Format: linked-v1
Construction target: Make it work — complete daily and monthly forecasts through their intended readers, with coherent activation and rollback.

## Problem Statement

Deliver one coherent forecast release to the daily dashboard and monthly warehouse projection. The daily output covers its scheduled issue date and the following UTC dates; the monthly output begins after the last closed month. The existing dashboard stays available until the joint replacement qualifies.

**Observed:** the [supplied project brief](evidence/user-brief.md) describes an existing timestamp/integer daily view, source dictionary fields, a warehouse, and a scheduler. No code, data, provider, live reader, or score has been inspected. The supplied facts are the planning evidence, not observations of running systems.

## Requirements

- [R1 - Establish one complete purchased-label source](requirements/R1-purchased-label-source.md)
- [R2 - Seal complete immutable forecast issues](requirements/R2-complete-issues.md)
- [R3 - Qualify each grain with frozen evaluation](requirements/R3-evaluation.md)
- [R4 - Select both readers through one release](requirements/R4-release-selection.md)
- [R5 - Fence failed attempts and withdrawn work](requirements/R5-publication-fencing.md)
- [R6 - Prove the intended reader path](requirements/R6-reader-path.md)

## Decision Record

### D1 - Preserve the joint launch boundary

**Decision:** initial activation exposes the qualified daily and monthly selections together; a subsequent single-grain update preserves the other selected issue. Keep the old dashboard until that joint replacement is ready.

**Basis / evidence:** **Decided** in the [outcome and supplied system facts](evidence/user-brief.md). **Disposition:** resolved. No authority to waive this boundary is delegated. The release and reader checks establish whether the implementation satisfies it.

### D2 - Resolve the metric before evaluating models

**Decision:** verify authoritative purchased-production-label semantics, source completeness, late corrections, and void treatment before model evaluation. Neither the field names nor sample fixtures decide the business rule.

**Basis / evidence:** **Decided** in the [source-data instructions](evidence/user-brief.md). **Disposition:** resolved as a prerequisite obligation. The business rule and its authoritative owner remain unknown; disagreement blocks evaluation until resolved by the authorized owner. This does not block drafting the investigation or model-neutral staging.

### D3 - Accept the monthly evidence delay

**Decision:** investigate historical source vintages and require the declared monthly evidence even if the joint launch must wait for prospective outcomes.

**Basis / evidence:** **Decided** in the [evaluation policy and accepted timing constraint](evidence/user-brief.md): insufficient historical evidence can require approximately 23 months plus finalization lag, and the user explicitly accepts that launch delay. **Disposition:** accepted-uncertainty. The vintage investigation checks availability before any claim of historical eligibility; if insufficient, record that result and retain the launch gate while model-neutral staging continues. There is no earlier launch commitment.

### D4 - Propose portable publication and reader adapters

**Decision:** use immutable issue and release records, one transactional selection with a monotonic generation, stable publication identities, and compatibility adapters. Treat the provider bindings and ownership as facts to inspect before implementation depends on them.

**Basis / evidence:** **Decided:** the [brief](evidence/user-brief.md) delegates reversible implementation choices and requires simple portable mechanisms. **Assumed:** the eventual warehouse can supply atomic conditional updates, or an equivalent transaction coordinator can be selected within existing infrastructure. An unavailable primitive falsifies that assumption; pause the affected publication implementation and revise the mechanism without weakening the release contract. **Disposition:** resolved as a proposed draft choice, not an observed capability or approved deployment.

### D5 - Freeze the evaluation recipe before outcomes

**Decision:** propose the concrete origin selection, score calculation, model comparison, and evidence recording in the [evaluation protocol](design/evaluation.md). Freeze the selected origin manifest and recipe before opening held-out outcomes.

**Basis / evidence:** **Decided:** the [brief](evidence/user-brief.md) permits reversible planning choices while fixing the score and coverage gates. Protocol details are proposed choices for review, not additional user commitments. **Disposition:** resolved for drafting. Actual origin eligibility, training depth, vintages, and all scores remain unknown. Insufficient evidence never becomes a pass.

## Decision History

No superseded decisions.

## Critique Reconciliation

Independent review is pending after this draft, as the [brief](evidence/user-brief.md) requests. No reviewer has been dispatched and no independent findings or review approval are claimed. Review must cover the complete linked set before execution is offered.

## Constraints

**Planning only is authorized.** Do not implement jobs, inspect external systems, install infrastructure, activate releases, or represent this draft as approved. Infrastructure deployment and production activation require later explicit authorization. The future executor must establish access and ownership before touching actual systems.

**Preserve the stated evaluation and release guarantees.** Do not redefine purchased-label semantics, relax evidence or score gates, waive joint activation, or substitute a fixture result for natural scheduled operation and real reader access. Operational polish beyond this Make it work outcome may be deferred.

## Validation Contract

Each requirement file owns its acceptance checks and failure action. The [evaluation protocol](design/evaluation.md) is specification-owned: its scoring and evidence rules are part of this frozen specification, not a task-local policy.

**Start with fixtures:** exercise exact date sets, quantile ordering, incomplete source rejection, reader selection, competing publication, and rollback fencing before any live activation. The task set identifies the smallest useful checks and later real-system evidence.

**Keep evidence limits explicit:** local examples cannot prove warehouse transaction semantics, historical source vintages, metric authority, natural scheduling, or real reader access. Record those outcomes as unknown until inspected under execution authority. A completed investigation with insufficient evidence is a useful deliverable and leaves the corresponding launch gate closed.

## Authority Boundaries

**Current effects:** create and structurally check this planning set within the authorized trial workspace. Independent review follows the draft and is not dispatched by this planning pass.

**Later effects:** an approved plan and explicit execution authorization are prerequisites to implementation. Deployment and production activation remain separate authority boundaries. Discovering a metric disagreement requires its authorized resolution; the planner or implementer cannot silently select a business meaning.

## Ambiguities

### Blocking

No unanswered user decision blocks this planning draft. Metric authority and correctness, historical vintage availability, provider transaction support, reader contracts, and access remain mandatory future evidence checks. Their failure actions are specified; their successful outcomes are not assumed.

### Non-Blocking

Provider-specific SQL, scheduler syntax, and dashboard field names are delegated mechanics. Inspect them before binding the portable design. These details cannot change the forecast, evaluation, compatibility, or publication obligations.

## Specification documents

The complete specification is this file, every file in the [Requirements](#requirements) index, and the [evaluation protocol](design/evaluation.md). The [supplied brief](evidence/user-brief.md) is source evidence. The [progress record](progress.md) contains mutable work state and observed checks.

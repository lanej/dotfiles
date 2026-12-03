# T5 - Implement atomic selection and rollback

Build the sole selection writer and demonstrate its conflict, idempotency, and rollback behavior. This task implements [R4 - Select both readers through one release](../requirements/R4-release-selection.md) and [R5 - Fence failed attempts and withdrawn work](../requirements/R5-publication-fencing.md).

**Predecessors:** [T4 - Stage and validate immutable issues](T4-issue-staging.md) must provide validated fixture issues. [T1 - Establish metric and system contracts](T1-contracts.md) must establish the target's atomic primitive before provider-bound implementation. A local logical prototype can use a fixture transaction model while that evidence is pending.

**Deliverable:** the coordinator and operation ledger implementing the [publication protocol](../design/publication.md), plus observed concurrency and recovery checks. Use isolated state; do not touch a production selection.

## Race two publishers before adding rollout steps

**First useful check:** submit two operations against the same generation and prove exactly one commits without losing the unchanged grain. Check the durable selection and receipt, not just caller return codes.

**Exercise recovery:** demonstrate initial pair activation, daily-only and monthly-only updates, later rollback, first-activation rollback to legacy, lost commit response, stable retry, changed-payload rejection, invalid issue rejection, and a stale pending attempt after rollback. Confirm that withdrawn operations remain withdrawn and generation never decreases.

## Complete when

Recorded fixtures establish the named invariants and distinguish conflict, invalid input, committed retry, and withdrawal. On the chosen platform, selection and receipt must be atomic under tested competing calls; fixture-only success remains labeled as such if platform access is unavailable.

**Required before activation:** prove the actual primitive and permissions in the deployment target, keep one coordinator ownership boundary, and require the qualified issue/source gates. Serialize schema and control-state changes with reader integration.

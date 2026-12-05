# T6 - Bind readers and scheduled producers

Connect the immutable issue and selection contracts to both reader adapters and the scheduler while preserving the legacy dashboard. This task implements [R6 - Prove the intended reader path](../requirements/R6-reader-path.md), [R4 - Select both readers through one release](../requirements/R4-release-selection.md), and the horizon contract in [R2 - Seal complete immutable forecast issues](../requirements/R2-complete-issues.md).

**Predecessors:** [T4 - Stage and validate immutable issues](T4-issue-staging.md), [T5 - Implement atomic selection and rollback](T5-release-coordinator.md), and the actual reader/access/scheduler contracts from [T1 - Establish metric and system contracts](T1-contracts.md). A passing model evaluation is not needed for isolated model-neutral staging.

**Deliverable:** the compatibility daily adapter, monthly projection, scheduled-origin input bindings, stable operation/issue identity rules, and reader/scheduler fixture results. Follow [data and readers](../design/data-and-readers.md) and [publication](../design/publication.md).

## Pin one selection through a concurrent change

**First useful check:** resolve a fixture selection, publish a newer pair during the read, and show that the original read still returns its complete pinned issue. Resolve a shared token across both adapters and confirm the selected identities.

**Preserve caller behavior:** use observed daily field names and timestamp/integer semantics. Keep the legacy selection active during staging. Exercise the new monthly projection, a scheduled UTC origin, a delayed trigger, and a retry using the original stable identities and expected generation.

## Complete when

The fixtures show correct caller shapes, exact issue selection, delayed-run horizon preservation, and no independent per-reader activation flag. Document the actual scheduler trigger cadence, access roles, and cache/refresh behavior discovered from the existing system; do not invent a deployment schedule.

**Required before activation:** authorized deployment, actual reader access, provider behavior and source/model qualification remain required. Synthetic scheduler invocations are not natural scheduled-operation evidence.

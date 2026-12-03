# T7 - Exercise the complete staged path

Demonstrate the representative producer-to-reader path and its failed-publication/recovery cases in an isolated environment. This task checks [R1 - Establish one complete purchased-label source](../requirements/R1-purchased-label-source.md), [R2 - Seal complete immutable forecast issues](../requirements/R2-complete-issues.md), [R4 - Select both readers through one release](../requirements/R4-release-selection.md), [R5 - Fence failed attempts and withdrawn work](../requirements/R5-publication-fencing.md), and [R6 - Prove the intended reader path](../requirements/R6-reader-path.md).

**Predecessors:** [T4 - Stage and validate immutable issues](T4-issue-staging.md), [T5 - Implement atomic selection and rollback](T5-release-coordinator.md), and [T6 - Bind readers and scheduled producers](T6-readers-scheduler.md) with working staged contracts. Evaluation may still be pending.

**Deliverable:** one linked staged acceptance record mapping each check to fixture input, observed reader output, operation receipt, and pass/fail/unknown. Do not reuse a planned expectation as an observed result.

## Trace one pair end to end

**First useful check:** run the representative complete daily and monthly fixtures through sealing, joint activation, pinned reads, and rollback. Confirm the old dashboard selection before activation and after first-activation rollback.

**Run the failure matrix:** use the malformed-source/date/quantile cases and competing/lost-response/stale-retry cases already defined in the requirement and design files. Record the selected identities and generation after each operation. Run provider-bound checks where authorized; preserve their distinction from a local fixture model.

## Complete when

The record covers the complete staged path and every applicable fixture condition, with failures repaired and rerun within authorized scope or recorded as blockers. A passing staged result does not certify real access, natural scheduler operation, model qualification, or production activation.

**Required before activation:** [T3 - Evaluate and select each grain](T3-model-evaluation.md) must separately pass both grains. The source must be complete, the actual platform checks must pass, and deployment/activation authority must exist.

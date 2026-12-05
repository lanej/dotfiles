# T3 - Evaluate and select each grain

Produce a reproducible qualification decision for the daily and monthly models. This task satisfies [R3 - Qualify each grain with frozen evaluation](../requirements/R3-evaluation.md), using [R1 - Establish one complete purchased-label source](../requirements/R1-purchased-label-source.md) and the ordered output contract in [R2 - Seal complete immutable forecast issues](../requirements/R2-complete-issues.md).

**Predecessors:** [T1 - Establish metric and system contracts](T1-contracts.md) with resolved metric/finalization semantics; [T2 - Establish eligible evaluation evidence](T2-evidence-inventory.md) with the required eligible inputs/outcomes. An insufficient-evidence inventory leaves this evaluation blocked.

**Deliverable:** the sealed manifest, candidate and baseline prediction records, exact score/coverage report by grain, selected model or no qualifying model, and independent gate outcomes.

## Freeze first, evaluate second

**First useful check:** hand-calculate the declared score for a small fixture with inside/below/above-interval outcomes and compare the scorer's output. Confirm the manifest records origins and input vintages before the holdout reader can open outcomes.

**Apply the [evaluation protocol](../design/evaluation.md):** fit causal candidate and baseline forecasts; verify all horizon cells and ordered quantiles; open finalized outcomes only after the freeze; score both models; and select under the declared tie/fallback rule. Retain exposed holdouts and negative findings so revisions cannot silently reuse them as fresh evaluation.

## Complete when

The full report is reproducible from referenced inputs and configuration, labels each grain's gate `passed`, `failed`, or `insufficient evidence`, and states its evidence limits. A failed or insufficient report is a completed analysis and does not enable release.

**Required before activation:** both grain gates must pass and the selected live issue models must match that qualification. Any missing or failed grain retains the existing dashboard and blocks the joint launch. This task has no committed completion date while monthly evidence is unavailable.

# T8 - Activate and verify the real reader path

Complete the Make it work outcome on the intended systems, with actual reader, scheduling, activation, and rollback evidence. This task verifies the [complete requirement set](../spec.md#requirements) and uses the [publication protocol](../design/publication.md) for all selection changes.

**Predecessors:** [T1 - Establish metric and system contracts](T1-contracts.md) with resolved source and platform/access contracts; [T3 - Evaluate and select each grain](T3-model-evaluation.md) with both gates passed; [T7 - Exercise the complete staged path](T7-staged-acceptance.md) with passing relevant checks. Completed reports with failed or insufficient gates do not satisfy these outcomes.

**Required before activation:** explicit infrastructure-deployment authority where deployment is needed, explicit production-activation authority, current complete source evidence, sealed qualified daily/monthly issues, proven real-platform atomicity and reader access, and a known prior selection for rollback. This draft provides none of those permissions or completed results.

**Deliverable:** deployed authorized bindings and a requirement-linked verification report citing real scheduled runs, issue/source metadata, actual dashboard and warehouse results, publication receipts, and recovery evidence.

## Inspect the real readers before moving their selection

**First useful check:** after obtaining appropriate execution/access authority, make read-only queries to both intended reader paths, confirm identity/access and the preserved legacy state, and reconcile their actual contract to the staged adapter. Stop before an unapproved deployment or activation effect.

**Deploy only under its authority:** install or bind the validated components on the chosen platform and rerun the checks that depend on real transaction and access behavior. Keep the existing dashboard selected until all launch prerequisites pass.

**Activate and prove recovery:** record the prior selection; atomically select the qualified pair; query both readers under the same token; exercise the authorized rollback and confirm restoration with generation fencing. If the activation or reader checks fail, retain or restore the prior coherent state and record the failed result. A later fresh activation must have its own operation identity and the required authority; do not replay withdrawn work.

**Observe natural scheduling:** retain one naturally triggered daily run and one naturally triggered monthly run, with their original scheduled origins, inputs, selected issues and actual reader outputs. Manual trigger success is useful rehearsal but cannot substitute for these observations. No fixed launch or observation-completion date is promised while evidence is pending.

## Complete when

The verification record maps every requirement to actual evidence and reports pass/fail/unknown within its limits. Mark the specification Verified only when the full agreed outcome is demonstrated. If authority, evidence, or access is missing, record the specific blocker and preserve completed independent work without claiming final acceptance.

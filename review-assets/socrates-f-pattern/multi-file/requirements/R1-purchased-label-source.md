# R1 - Establish one complete purchased-label source

Use the same authoritative purchased-production-label definition for daily and monthly forecasts. Resolve how `label_id`, `purchased_at`, `is_production`, `voided_at`, corrections, and late arrivals determine membership and event time before evaluating models.

**Source:** the [supplied dictionary and metric instructions](../evidence/user-brief.md). Field names alone do not settle late corrections or void semantics.

## Acceptance checks

- **Establish authority:** identify the metric owner and authoritative query or written definition; document label identity, purchase-time grouping, production filtering, correction and void treatment, and the meaning of finalized outcomes. Resolve any disagreement before evaluation.
- **Reconcile grains:** aggregate the same qualifying label events into UTC days and calendar months, and reconcile daily totals to the monthly result over complete matching periods.
- **Prove completeness:** record expected and received source partitions, the extraction cutoff, source watermark, known late-arrival/finalization treatment, and source reference. Distinguish a legitimate zero from missing input; do not publish an issue whose source is incomplete or whose completeness cannot be established.
- **Exercise corrections:** use fixtures with duplicate label identities, non-production labels, boundary timestamps, voids and corrections on either side of the origin cutoff. Derive expected counts from the resolved metric definition before executing these cases.

**Failure action:** unresolved meaning blocks model evaluation; incomplete sources block the affected forecast issue. Report the missing decision or evidence without selecting a convenient substitute definition.

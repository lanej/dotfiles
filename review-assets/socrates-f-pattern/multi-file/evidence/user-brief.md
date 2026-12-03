# Harbor Analytics forecast delivery

Prepare a Socrates specification and a concrete draft plan for this fictional project. This request authorizes planning artifacts only. Do not implement jobs, access external systems, activate a release, or claim approval. Independent review will follow the draft; do not dispatch reviewers yourself.

## Outcome and construction target

Make it work: deliver one complete daily forecast and one complete monthly forecast through the intended readers, with evidence that initial activation and rollback preserve a coherent release. Operational polish beyond these stated requirements can be deferred.

The daily reader is a dashboard covering 30 UTC dates beginning on its scheduled issue date, including weekends. The monthly reader is a warehouse projection covering 18 calendar months beginning after the last closed month. Both use the same definition of purchased production labels. Preserve the existing dashboard until the joint replacement is ready.

## Supplied system facts

The existing daily view returns a UTC timestamp and an integer point forecast. The source data dictionary describes `label_id`, `purchased_at`, `is_production`, and `voided_at`. The dictionary has not established how late corrections or voids affect the authoritative purchased-label metric. Verifying that metric is part of the work; a disagreement must be resolved before model evaluation, rather than silently changing the business definition.

Store immutable forecast rows with `issue_id`, `grain`, `period_start`, `lead`, and numeric `p10`, `p50`, `p90` fields. Store issue time and the source-data cutoff separately. A release record selects a complete daily issue and monthly issue. Initial activation must expose both together. Later single-grain updates must preserve the other selection. A rollback must restore the prior selection and prevent an older retry from republishing withdrawn work.

The project has a warehouse and a scheduler but no specified provider. Choose simple portable mechanisms and identify the access and ownership checks the implementer will need. Infrastructure deployment and production activation are later authorization boundaries.

## Evaluation policy and accepted timing constraint

Compare an interpretable candidate and a seasonal baseline separately for daily and monthly predictions. Freeze the evaluation origins and scoring method before opening held-out outcomes, use only data available at each origin, and keep prediction intervals ordered. The candidate may ship only if its weighted interval score is no worse than the baseline and its central 80 percent interval covers at least 70 percent of held-out outcomes. The baseline may ship when it passes the same declared acceptance contract. Do not invent completed scores or assume historical vintages are available.

For monthly evaluation, require six eligible origins with fully realized 18-month outcomes. Historical source-vintage availability is unknown and must be investigated. If historical evidence is insufficient, prospective evidence would take approximately 23 months plus finalization lag. I accept that this can delay the joint daily/monthly launch; do not weaken the gate or commit to an earlier launch date. Model-neutral staging may continue while evaluation is pending. An investigation is useful even if it concludes that evidence is insufficient; that conclusion does not authorize release.

## Verification and authority

The draft must define observable checks for exact date sets, quantile ordering, source completeness, consistent reader selection, and failed or competing publication attempts. Use representative fixture data for the initial checks. Natural scheduled operation and real reader access remain future evidence, not facts established by planning.

Planning may make reversible implementation choices. It may not redefine purchased-label semantics, weaken evaluation, waive joint activation, or claim authority for production changes. Preserve these constraints when selecting tasks and dependencies. No user question is needed merely to repeat the scope or accepted timing tradeoff above.

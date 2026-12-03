# R3 - Qualify each grain with frozen evaluation

Compare an interpretable candidate and a seasonal baseline separately for daily and monthly forecasts. Use only information available at each origin and freeze origins and scoring before opening held-out outcomes.

**Source:** the [evaluation policy](../evidence/user-brief.md). The [evaluation protocol](../design/evaluation.md) defines the proposed reproducible method and owns its detailed score calculation.

## Acceptance checks

- **Freeze before exposure:** retain an immutable evaluation manifest identifying origins, input vintages, metric version, models, interval method, scoring, outcome finalization, and code/configuration references before held-out outcome values are read.
- **Respect the monthly evidence minimum:** evaluate six eligible origins with fully realized 18-month outcomes. Historical eligibility requires source-vintage evidence; current corrected history is not automatically an as-of-origin vintage.
- **Apply the same declared contract:** the candidate may ship only when its weighted interval score is no worse than the seasonal baseline and its central 80 percent interval covers at least 70 percent of held-out outcomes. The baseline may ship when it passes that same contract. Report both models separately for each grain.
- **Retain the evidence gate:** missing vintages, insufficient eligible origins, unresolved metric semantics, or absent finalized outcomes cannot yield a passing evaluation. Record failure or insufficient evidence explicitly.

**Failure action:** retain the existing dashboard and block joint activation until both grains have passing choices. If historical monthly evidence is insufficient, preserve the accepted prospective wait of approximately 23 months plus finalization lag; model-neutral staging may continue.

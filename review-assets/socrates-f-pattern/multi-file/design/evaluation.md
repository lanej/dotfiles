# Freeze evaluation before opening outcomes

Specification ownership: spec v1

**Proposed method:** score both grains independently with one common score definition, immutable origin manifests, and as-of-origin inputs. The fixed shipping thresholds are owned by [R3 - Qualify each grain with frozen evaluation](../requirements/R3-evaluation.md); this document supplies the concrete recipe.

## Identify eligible origins without inspecting scores

**Resolve the metric first.** Obtain the semantics, close/finalization policy, and source-vintage references required by [R1 - Establish one complete purchased-label source](../requirements/R1-purchased-label-source.md). Separate the as-of input snapshot from the later finalized outcome snapshot. A later correction must not leak backward into an origin's training input.

**Daily proposal:** select the 28 most recent eligible daily scheduled origins from the declared evaluation window, using availability and finalization metadata before opening outcome values. Each origin must have the complete 30-day outcome horizon. The 28-origin choice is a draft evaluation-design choice; it adds no new score threshold.

**Monthly proposal:** select the six most recent eligible monthly origins in the declared evaluation window, using the same metadata-only selection. Each has its complete 18-month horizon and an authentic source snapshot or an auditable reconstruction of information available at that origin. If that historical set is unavailable, report insufficient evidence; do not substitute present-day corrected history. Historical origins need not be consecutive; prospective monthly origins follow a consecutive monthly schedule.

**Prospective fallback:** preserve an origin snapshot at each of six consecutive monthly issue times. The sixth origin occurs five months after the first and its last outcome lies 18 months later, yielding approximately 23 months plus finalization lag. This is the user's accepted possibility, not an early-launch estimate. Establish actual calendar dates after origin scheduling and finalization are known.

**Freeze a manifest:** record origin timestamps, horizon sets, source snapshot identities/digests, available training range, metric version, close/finalization rule, outcome snapshot identifiers, model/interval definitions, aggregation weights, tie handling, and code/configuration identifiers. Seal the manifest before revealing held-out outcome values. If eligibility cannot be proved from metadata, stop and report the limitation.

## Compare interpretable models without future information

**Seasonal baseline:** daily seasonal-naive forecasts repeat the last available weekday cycle; monthly forecasts repeat the last available annual calendar-month cycle. Record the exact training endpoint at each origin. If the required seasonal history does not exist, mark the baseline unavailable and the comparison insufficient.

**Candidate proposal:** a linear trend plus calendar-season effects: weekday indicators for daily forecasts, month-of-year indicators for monthly forecasts. Fit only to data available at the origin. Retain coefficients and training bounds for inspection; do not tune the candidate on held-out outcomes.

**Interval proposal:** form lead-specific empirical error quantiles from rolling forecasts completed strictly before each evaluation origin, using all eligible earlier rolling-origin errors for each model under the same window rule. Add the ordered 10th, 50th, and 90th percentile residuals to each point prediction and clip at zero for count forecasts. Use only errors whose full horizon is finalized and available before the evaluation origin. Compute each quantile by linear interpolation at index `(n-1)*p` in the sorted residuals; no residuals means insufficient evidence, never permission to borrow later errors. Use all available eligible training history at each origin, and record its exact bounds in the manifest. Implementation mechanics cannot change the score or shipping thresholds.

## Calculate the score and coverage exactly

Let `l=p10`, `m=p50`, `u=p90`, and observed count `y`. With `alpha=0.2`:

```text
IS80 = (u-l) + 10*(l-y)*I(y<l) + 10*(y-u)*I(y>u)
WIS  = (0.5*abs(y-m) + 0.1*IS80) / 1.5
covered = I(l <= y <= u)
```

**Aggregate equally:** take the arithmetic mean of WIS across every origin/lead cell within a grain, and coverage as covered cells divided by all cells in that grain. Report the cell count, origin count, lead breakdown, score, and coverage for each model. Daily and monthly scores are never pooled. Missing or invalid cells invalidate the declared evaluation rather than being silently dropped.

**Apply the contract uniformly:** each model is compared with the seasonal baseline WIS and the common coverage requirement in [R3 - Qualify each grain with frozen evaluation](../requirements/R3-evaluation.md). The baseline's comparison with itself is equality; its coverage still must pass. This does not create a separate, easier baseline policy. Ordered valid intervals and valid evidence remain prerequisites for either choice.

**Select deterministically:** choose the candidate when it qualifies and strictly improves WIS; otherwise choose a qualifying baseline. On an exact WIS tie, prefer the simpler baseline if it qualifies. If only the candidate qualifies, select it. If neither qualifies, the grain has no release choice.

## Preserve negative results and selection limits

**Emit one reproducible report** with the frozen manifest, predictions, outcome references, per-grain/model scores, qualification result, and selection rationale. Use `passed`, `failed`, or `insufficient evidence` for the release gate. A report can be complete while its gate is failed or insufficient.

**Do not retune against exposed holdouts.** A substantive protocol/model change requires a new recorded evaluation design and unexposed evidence; merely relabeling the already-opened holdout does not restore blindness. Keep the original result available.

**Interpret coverage narrowly:** overlapping horizons create dependent observations, and passing this empirical contract does not prove future calibration. No additional confidence-interval gate is introduced. Preserve the user's declared criterion and report the evidence actually available.

# R2 - Seal complete immutable forecast issues

Store immutable forecast rows with `issue_id`, `grain`, `period_start`, `lead`, and numeric `p10`, `p50`, `p90`. Store issue time and source-data cutoff separately. Each issue contains exactly one complete grain.

**Source:** the [forecast horizons and storage contract](../evidence/user-brief.md).

## Acceptance checks

- **Match daily dates exactly:** for scheduled UTC date D, the set is D through D+29 inclusive, with leads 1 through 30. Include weekends; actual completion time and retries do not move D.
- **Match monthly periods exactly:** for last closed calendar month M, the set is the first day of each month M+1 through M+18, with leads 1 through 18. Obtain M from the resolved source-close contract rather than assuming the previous calendar month is finalized.
- **Reject malformed issues:** detect missing, extra, duplicate, or misaligned periods; nonnumeric/nonfinite quantiles; and any row violating `p10 <= p50 <= p90`. Validate the entire expected set, not row count alone.
- **Preserve identity and provenance:** repeated writes of the same issue have identical content or fail; no update overwrites a sealed issue. Issue metadata identifies the source cutoff, actual issue time, scheduled origin, metric version, and model/evaluation provenance.

**Failure action:** do not seal or select a malformed or incomplete issue. Preserve the current reader selection and record the failed attempt.

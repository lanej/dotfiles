# Keep issues immutable and readers compatible

**Proposed change:** extend a timestamp/integer daily view into two reader adapters backed by one versioned release selection. Forecast generation owns immutable values; publication owns which complete pair readers see.

## Before and after

**Observed from the brief:** the old daily view returns a UTC timestamp and an integer point forecast. Its actual names, timestamp semantics, rounding behavior, caller query, access roles, and cache behavior have not been inspected. There is no supplied existing monthly interface.

```text
Before — illustrative aliases, not observed field names:
DailyViewRow { utc_timestamp: timestamp, point_forecast: integer }

After — internal immutable forecast representation:
ForecastIssue {
  issue_id: opaque_id, grain: daily|monthly,
  issued_at: UTC_timestamp, source_cutoff: UTC_timestamp,
  scheduled_issue_date?: UTC_date, last_closed_month?: year_month,
  source_manifest_ref: reference, metric_version: id,
  model_ref: id, evaluation_ref: id, content_digest: hash
}
ForecastRow {
  issue_id: opaque_id, grain: daily|monthly,
  period_start: date, lead: integer,
  p10: numeric, p50: numeric, p90: numeric
}
Release {
  release_id: opaque_id,
  daily_issue_id: opaque_id, monthly_issue_id: opaque_id
}
Selection {
  singleton_key: constant,
  generation: increasing_integer,
  mode: legacy|pair, release_id?: opaque_id
}
PublicationOperation {
  operation_id: opaque_id, expected_generation: integer,
  payload_digest: hash, prior_selection: value,
  resulting_selection?: value,
  outcome: committed|conflict|invalid|withdrawn
}
```

**Separate timestamps:** `issued_at` records actual sealing time; `source_cutoff` bounds known data. The scheduled daily date and last closed monthly period define the horizon independently. A delayed job must not shift its horizon to its actual completion date.

**Seal once:** keep partial writes in staging. The producer validates source completeness and the exact period/quantile contract, then atomically seals metadata and rows. One issue has one grain, unique leads, and unique period starts; enforce a composite reference to prevent row/issue grain disagreement. Sealed rows are insert-only, and a repeated issue identity with a different digest is rejected.

## Own identities and relationships

```mermaid
classDiagram
    class ForecastIssue {
      issue_id
      grain
      issued_at
      source_cutoff
    }
    class ForecastRow {
      issue_id
      period_start
      lead
      p10 p50 p90
    }
    class Release {
      release_id
      daily_issue_id
      monthly_issue_id
    }
    class Selection {
      generation
      mode
      release_id
    }
    ForecastIssue "1" *-- "18 or 30" ForecastRow : sealed rows
    Release "0..*" --> "2" ForecastIssue : one per grain
    Selection "1" --> "0..1" Release : active pair
    style ForecastIssue fill:#111827,color:#f8fafc,stroke:#94a3b8
    style ForecastRow fill:#111827,color:#f8fafc,stroke:#94a3b8
    style Release fill:#111827,color:#f8fafc,stroke:#94a3b8
    style Selection fill:#111827,color:#f8fafc,stroke:#94a3b8
```

**Generation prevents reuse of old authority:** the selection advances even when rollback restores an older pair. The coordinator alone writes selection and operation outcomes. Producers cannot select their own outputs; readers cannot update any of these records.

**Legacy is an explicit mode:** before activation, the dashboard continues to use the old view and the monthly adapter returns `NO_ACTIVE_RELEASE`. A pair-mode release always references two sealed qualifying issues. Restoring legacy mode during first-activation rollback restores the old dashboard and removes the new monthly selection in the same transition; it does not manufacture a prior monthly forecast.

## Pin the reader selection once

```text
resolveSelection() ->
  { generation: 12, mode: "pair", release_id: "release-A" }

readDaily(selection_token) ->
  { release_id: "release-A", issue_id: "daily-A", rows: [...] }

readMonthly(selection_token) ->
  { release_id: "release-A", issue_id: "monthly-A", rows: [...] }

Errors: NO_ACTIVE_RELEASE, UNKNOWN_SELECTION, MISSING_SEALED_ISSUE
```

**Keep coordination inside the reader boundary:** the adapter resolves the selected issue and reads only that immutable issue. Existing dashboard callers retain their row contract; the adapter holds the token internally. Cross-reader verification can explicitly pin a shared token. Separate reads that straddle a later publication may observe different coherent releases; the guarantee is a consistent selection per pinned read, not simultaneous visibility in every independent client cache.

**Adapt the daily point forecast:** propose target-period midnight UTC plus `floor(p50 + 0.5)` as a nonnegative integer projection. Treat this as a compatibility proposal until the actual old timestamp and integer semantics are inspected. Preserve the actual field names and existing caller expectations; any material conflict requires a documented revision before replacing that view. The quantile storage remains numeric and unrounded.

**Expose monthly quantiles:** the new warehouse projection includes release/issue identities, month start, lead, and numeric p10/p50/p90, read through the selected monthly issue. No GUI redesign is proposed; the unchanged dashboard is the daily reader. Inspect its cache/refresh behavior so it cannot retain one independently managed forecast selector after cutover.

## Trace one representative horizon

**Daily fixture:** scheduled date `2026-12-01`, issued at `2026-12-01T06:00:00Z`, source cutoff `2026-12-01T00:00:00Z`, leads 1–30 map exactly to `2026-12-01` through `2026-12-30`. A retry issued on December 2 keeps that same set.

**Monthly fixture:** last closed month `2026-11`, leads 1–18 map to month starts `2026-12-01` through `2028-05-01`. These are fixture values; November closure has not been established in a real source.

**Reader exchange:** after selecting a release containing these two issues, a shared selection token returns their complete row sets. A daily row with p10=80, p50=100.4, p90=123.8 remains numeric in storage and yields integer 100 through the proposed compatibility adapter.

**Boundary stability:** replacing the scheduler provider or model implementation changes producer bindings and provenance, not the reader row contract or publication protocol. Changing purchased-label meaning is consequential and cannot hide behind that internal replacement.

Diagrams are editable Mermaid source with dark node styling. Rendering has not been inspected.

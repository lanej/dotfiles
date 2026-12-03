# Publish one pair and fence every transition

**Proposed mechanism:** an atomic conditional transaction owns the active selection and operation receipt. A monotonic generation and stable operation identity make lost responses, competing writers, and rollback retries distinguishable without exposing provider coordination to readers.

## Separate policy from mechanism

```mermaid
flowchart TD
    S[Existing source and scheduler] --> P[Proposed forecast producer]
    P --> I[Proposed immutable issues]
    E[Proposed evaluation evidence] --> G[Proposed release validator]
    I --> G
    G --> C[Proposed publication coordinator]
    C --> A[Proposed selection and operation log]
    A --> D[Changed daily reader adapter]
    A --> M[New monthly reader adapter]
    I --> D
    I --> M
    L[Existing daily view] --> D
    classDef default fill:#111827,color:#f8fafc,stroke:#94a3b8
```

**Validator policy:** enforce complete issues, compatible metric meanings, and per-grain evaluation qualification. These rules come from the linked requirements; they are independent of SQL dialect or scheduler syntax.

**Coordinator mechanism:** serialize selection transitions, check operation identity, apply the expected-generation condition, and persist a receipt in the same transaction. Readers never coordinate two writes. Source completeness and model choice do not become reader responsibilities.

**Provider unknown:** verify transaction isolation, conditional update behavior, constraints, and the ability to keep the receipt and selection atomic. A scheduler single-writer convention alone is insufficient evidence because retries and competing manual attempts still exist. If the warehouse cannot provide the needed primitive, stop dependent publication work and propose an equivalent existing transactional store; no deployment is authorized by this draft.

## Define concrete operations and outcomes

```text
activatePair(
  operation_id="activate-A", expected_generation=0,
  daily_issue_id="daily-A", monthly_issue_id="monthly-A"
) -> COMMITTED { generation:1, release_id:"release-A" }

updateDaily(
  operation_id="daily-B", expected_generation=1,
  daily_issue_id="daily-B"
) -> COMMITTED { generation:2, release_id:"release-B",
                daily_issue_id:"daily-B", monthly_issue_id:"monthly-A" }

rollback(
  operation_id="rollback-B", expected_generation=2,
  restore_from_operation="daily-B"
) -> COMMITTED { generation:3, release_id:"release-A" }

retry operation "daily-B" -> WITHDRAWN { current_generation:3 }
retry pending older expected_generation=1 -> CONFLICT { current_generation:3 }
```

**Keep errors meaningful:** `INVALID_ISSUE` identifies incomplete, wrong-grain, unqualified, or incompatible selections; `CONFLICT` returns the current generation without rebasing the submitted operation; `IDEMPOTENCY_MISMATCH` rejects reuse of an operation identity with different input; `WITHDRAWN` prevents replay of an activation undone by rollback. A retry after a lost commit response returns the durable receipt and does not increment the generation again.

**Serialize the unchanged selection too:** a single-grain update reads and preserves the other issue inside the same transaction protected by expected generation. Competing daily and monthly updates from the same generation cannot both overwrite the selection. The loser reports conflict; a genuinely new scheduled or authorized operation may explicitly recompute from the current pair, while the stale attempt remains rejected.

## Trace commit, conflict, and recovery

```mermaid
flowchart TD
    A[Receive operation and fixed expected generation] --> B{Known operation?}
    B -->|Yes| C[Return receipt or withdrawal; never republish]
    B -->|No| D[Validate target and begin conditional transaction]
    D --> E{Generation still matches?}
    E -->|No| F[Record conflict; keep current selection]
    E -->|Yes| G[Commit pair selection, increment generation, save receipt]
    G --> H{Response received?}
    H -->|No| I[Retry same operation identity]
    I --> B
    H -->|Yes| J[Readers pin the committed selection]
    J --> K[Authorized rollback restores prior selection at a new generation]
    K --> L[Mark undone publication withdrawn in same transaction]
    L --> C
    classDef default fill:#111827,color:#f8fafc,stroke:#94a3b8
```

**Rollback changes control state only:** restore the prior selection captured in the operation receipt, increment generation, and mark the undone publication withdrawn in one transaction. Immutable forecast data and prior releases remain available for the restored selection. An older in-flight operation still carries its captured generation; it cannot acquire a new one implicitly. A rollback can itself be retried by its stable operation identity.

**Resolve uncertain commits before retrying effects:** if a client times out, look up its operation receipt. The atomic receipt/selection invariant distinguishes a committed operation from one that can safely retry with the same identity. Do not invent a replacement identity to bypass uncertainty.

## Challenge the guarantees with fixtures

**Start with an observable state:** legacy mode at generation 0. Stage the concrete issues in the [data and reader design](data-and-readers.md), then activate the pair. Validate both reader outputs using one pinned selection token.

**Compete from one generation:** submit two update operations at generation 1; exactly one commits. Confirm that the losing operation cannot silently overwrite the winner and that the unchanged grain is preserved.

**Rollback and retry:** restore the prior pair at a larger generation, then retry both the withdrawn committed operation and an older pending operation. Confirm withdrawal/conflict and the unchanged restored reader selection. Repeat first-activation rollback to check legacy mode and no active monthly release.

**Inject partial and ambiguous failures:** stop staging after some rows; submit an unsealed issue; change one payload under an existing operation ID; lose the commit response; fail before commit. The assertions follow [R4 - Select both readers through one release](../requirements/R4-release-selection.md) and [R5 - Fence failed attempts and withdrawn work](../requirements/R5-publication-fencing.md).

**Verify the real primitive later:** local fixture success demonstrates the logical protocol under the fixture transaction model. Actual concurrency behavior, access boundaries, scheduling, and readers still require evidence on the authorized target platform.

Diagrams are editable Mermaid source with dark node styling. Rendering has not been inspected.

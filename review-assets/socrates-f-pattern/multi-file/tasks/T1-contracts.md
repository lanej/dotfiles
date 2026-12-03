# T1 - Establish metric and system contracts

Establish the source meaning and platform contracts before evaluation or real-system integration depends on them. This task implements [R1 - Establish one complete purchased-label source](../requirements/R1-purchased-label-source.md) and supplies compatibility/atomicity evidence for [R4 - Select both readers through one release](../requirements/R4-release-selection.md), [R5 - Fence failed attempts and withdrawn work](../requirements/R5-publication-fencing.md), and [R6 - Prove the intended reader path](../requirements/R6-reader-path.md).

**Predecessors:** None. Real-system inspection requires later execution authorization and actual permitted access.

**Deliverable:** a source/reader/provider contract record identifying the authoritative metric and owner; purchase/production/void/correction rules; close/finalization and completeness evidence; actual daily caller fields and semantics; access roles; warehouse transaction primitives; scheduler ownership; and unresolved blockers.

## Inspect the smallest consequential examples

**First useful check:** trace one label with a late correction or void through the authoritative query, its event history, and the dictionary. Surface disagreement before writing evaluation logic. In parallel, inspect one actual dashboard query and test the selected transaction primitive in an authorized isolated environment.

**Separate facts from proposals:** compare the inspected contracts to the [data and reader design](../design/data-and-readers.md) and [publication protocol](../design/publication.md). Confirm the timestamp and integer conversion; preserve the existing contract if the illustrative adapter does not match. Identify required source read, staging write, coordinator write, reader read, scheduler, and production-control roles without provisioning them under planning authority.

## Complete when

The record cites the inspected evidence, identifies the responsible owners and permitted operations, and reports each contract as resolved or blocked. A completed investigation can identify unresolved business meaning or an unavailable transaction primitive; it cannot establish the associated gate by documenting the gap.

**Required before dependent work:** model evaluation requires resolved metric/finalization semantics. Real publication implementation requires a proven atomic mechanism. Reader integration requires the observed caller contract. Escalate only unresolved consequential decisions; do not ask the user to repeat the accepted forecast scope.

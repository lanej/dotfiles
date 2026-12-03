# T4 - Stage and validate immutable issues

Build the model-neutral path that stages, validates, and seals a complete immutable issue. This task implements [R2 - Seal complete immutable forecast issues](../requirements/R2-complete-issues.md) and the completeness boundary in [R1 - Establish one complete purchased-label source](../requirements/R1-purchased-label-source.md).

**Predecessors:** None for local fixtures. Real-source binding requires the resolved metric, completeness and access outcomes from [T1 - Establish metric and system contracts](T1-contracts.md). No evaluation pass is needed for explicitly labeled staging fixtures.

**Deliverable:** the authorized staging implementation, schema/contract bindings, and a fixture result record covering the [data and reader design](../design/data-and-readers.md). Staged illustrative values carry no release qualification.

## Reject a nearly complete issue first

**First useful check:** create the representative daily date set, remove a weekend, and verify that exact-set validation rejects it even when another duplicate keeps the row count unchanged. Then validate the complete daily and monthly fixtures.

**Exercise the boundary:** test missing/extra dates, repeated leads, wrong monthly starts, crossed/nonfinite quantiles, incomplete-source manifests, distinct issue/cutoff timestamps, and delayed retries that retain their scheduled horizon. Seal only the complete valid issues; reject changed content under an existing issue identity.

## Complete when

The fixture evidence demonstrates each referenced output/completeness check, incomplete writes stay invisible to selection, and valid immutable issues can be retrieved by identity. Record provider-specific behaviors separately from the portable fixture results.

**Required before activation:** connect the validated path to the resolved authoritative source, current completeness evidence, qualified models, and permitted target infrastructure. Local synthetic input does not establish those conditions.

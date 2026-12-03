# R6 - Prove the intended reader path

Deliver one complete daily forecast to the actual dashboard and one complete monthly forecast to the actual warehouse projection. Preserve the existing dashboard until the joint replacement is ready.

**Source:** the [outcome and verification instructions](../evidence/user-brief.md). The only supplied existing interface facts are a UTC timestamp and an integer point forecast.

## Acceptance checks

- **Preserve compatibility:** inspect actual field names, timestamp meaning, integer conversion, caller access, and current dashboard behavior. Verify the compatibility adapter against that observed contract while the existing dashboard remains selected.
- **Validate fixtures first:** test exact dates, ordered quantiles, complete source handling, common release selection, failed publication, and rollback through the planned reader interfaces.
- **Observe the real path later:** after authorized deployment and activation, record actual reader queries/results, selected issue/release identities, and a natural scheduler-triggered daily and monthly run. Verify scheduled origin handling, distinct issue/cutoff times, and delivery to both intended readers.
- **Demonstrate coherent recovery:** retain evidence for initial joint activation and a rollback through the same reader-selection path. Fixture proof and staged rehearsals are labeled as such; they do not establish production behavior.

**Failure action:** do not report the Make it work outcome as verified while real reader, natural schedule, activation, or rollback evidence remains unknown. Use the defined rollback behavior if an authorized activation fails its checks.

# R5 - Fence failed attempts and withdrawn work

Rollback restores the prior reader selection while preventing older attempts from republishing withdrawn work. Failed and competing publication attempts preserve a coherent selection.

**Source:** the [rollback and failed-publication obligations](../evidence/user-brief.md).

## Acceptance checks

- **Restore the prior selection:** rollback from a later release restores its prior complete pair. Rollback of initial activation restores the preserved legacy-dashboard mode and removes the new monthly selection together.
- **Reject stale work:** advance a monotonic publication generation on activation, single-grain updates, and rollback. A delayed attempt holding a prior generation fails; an older retry cannot refresh its generation automatically.
- **Keep retries stable:** a retry reuses its operation identity and payload. A committed retry returns its recorded result without another state transition; a withdrawn operation reports withdrawal and cannot reactivate itself.
- **Exercise competing and failed writes:** inject two publishers using the same generation, a stale retry after rollback, a partial issue, an invalid issue reference, and a lost response after commit. Assert the selected pair, generation, and operation outcomes after each case.

**Failure action:** preserve the current coherent selection, report conflict/withdrawal/invalid input distinctly, and require a fresh authorized operation for genuinely new publication work. Do not overwrite an uncertain result by blindly retrying it as a new attempt.

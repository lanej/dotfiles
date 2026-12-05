# R4 - Select both readers through one release

Select complete daily and monthly issues with one release record. Initial activation exposes both together. Later single-grain updates retain the other selected issue.

**Source:** the [release-selection obligations](../evidence/user-brief.md).

## Acceptance checks

- **Activate the pair atomically:** an observer sees either the prior mode or a release containing both complete qualifying issues; never a new daily selection with no monthly selection, or a partially written pair.
- **Retain the other grain:** a daily-only update leaves the selected monthly issue identical, and a monthly-only update leaves the daily issue identical.
- **Read one selection:** both reader adapters resolve the same authoritative release mapping. A read pins its selection token so a concurrent publication cannot combine rows from different selections. Multi-reader comparisons use the same token.
- **Preserve common semantics:** the selected issues use the same purchased-label definition. Reject missing issues, wrong-grain references, unqualified choices, and incompatible metric versions.

**Failure action:** leave the active selection unchanged and return a reason the caller can distinguish from success. Model-neutral staging cannot make an issue release-eligible.

# Socrates document contract

Read this contract when creating or substantively revising a specification, plan, review, or verification report. Apply it across the selected session. Preserve existing approved artifacts on resume; presentation differences alone do not reopen settled work.

## Requirements and decisions are peer records

**Requirements answer "what MUST be true?"** Express an observable predicate with scope. Use **MUST**, **MUST NOT**, or a bounded **MUST** statement with comparator, value, units and baseline where they affect meaning. State a concrete acceptance signal and a counterexample that would fail it. A desired improvement is not automatically a feasible or measured outcome: record an experiment or unknown before promoting a specific threshold.

Examples: a grouped shipment **MUST** preserve every constituent's orientation mask; grouping **MUST NOT** accept parcels with no common allowed slab placement; a selected packing result **MUST** use at most one carton for the tested shipment and budget. Each has a possible falsifying result. Do not mistake a successful test run for proof beyond its tested scope.

**Decisions answer "what was chosen, and why?"** Name the approach, rationale, tradeoff, and condition for revisiting it. The decision stands without the interview. "Retain the upright grouped constructor as fallback because it packs completely" is useful; "the user selected improve PR 19" is not. A measurement belongs in evidence, and an investigation belongs in research/progress. Requirements are not repeated as decisions. If operator approval is material, record it in the authority/evidence field, not as the decision's rationale.

**Equal semantic status does not require identical storage.** In linked-v1, `spec.md` has peer `## Requirements` and `## Decision Record` sections. Requirements link to their single canonical file while decisions have stable named headings inline; either can refer to the other. Neither is a subordinate of the other, and a physical link does not make a requirement less authoritative. Reconcile existing approved records without a presentation-only migration.

## Entry points and canonical files

For new sessions with workspace writes, set `Document Format: linked-v1` in `spec.md` and `plan.md`. Keep all current planning content in the following locations and make it reachable through the two entry points:

- `spec.md`: intent, scope, constraints, authority, named decisions, material unknowns, and a linked requirement index. Its **Specification documents** section can refer to that index and adds any shared acceptance protocol that belongs to the frozen specification.
- `requirements/`: one independently reviewable requirement per file, such as `R1-keep-one-release.md`. Start with its descriptive heading and state a scoped **MUST/MUST NOT** or bounded **MUST** predicate, its observable pass/fail acceptance, and relevant units or baseline. Create only actual requirements.
- `plan.md`: the decision-facing overview and execution handoff. Its **Documents** section links the specification and every task, design, and review document in this revision. A linked task sequence can double as the task index.
- `tasks/`: one executable task per file, such as `T2-inventory-live-ownership-and-callers.md`. Include enough purpose, inputs, and completion criteria to start work from this file; link shared rules directly.
- `design/`: substantial shared protocols or design views used by multiple tasks. Keep a rule in one authoritative location. A specification-owned acceptance protocol is frozen with the specification; a plan revision cannot silently change it.
- `review.md` or `critique.md`: named findings, their concern, resolution links, disposition, reviewed version/revision, and evidence state. Short findings remain headed sections in one file.
- `progress.md` and `verification.md`: current execution state and observed acceptance evidence respectively. These are mutable records, separate from the approved planning content. Link to them when they exist; do not create empty evidence to satisfy an index.

Use one file per requirement or task, and one shared document per substantial protocol. Ordinary explanations need no ID or separate file. Keep overview summaries concise and link to the authoritative detail; do not copy requirements, acceptance thresholds, or task status into several places. `progress.md` owns current task state, `verification.md` owns acceptance results, and `spec.md` owns lifecycle state.

## Names and navigation

Define every referenced requirement, task, decision, and finding once under an ATX Markdown heading containing its stable ID, a hyphen, and a descriptive title: `# R1 - Keep one release`, `# T2 - Inventory live ownership and callers`, or `### D1 - Use the purchase event`. Use action or outcome titles short enough to scan. Preserve IDs through reordering; retain existing suffixes such as lettered subtasks and never reuse an ID for another item.

Use the exact canonical `ID - Title` as the visible label of every reference, with a direct inline Markdown link to its file or defining heading. A requirement or task file starts with its own definition; all other appearances link back. A review or verification section about an existing requirement uses its canonical link as the heading rather than redefining the ID. Code examples and machine data may contain literal identifiers. Ordinary domain notation, such as forecast quantiles, is not a plan-item reference.

Use descriptive filenames with stable ID prefixes. Keep paths stable when a short title changes where practical; repair labels and incoming links in the same revision. Prefer file links for individual requirements and tasks. For headed decisions or findings, use the renderer's heading fragment or an explicit stable HTML anchor where supported. Validate the actual target rather than guessing its slug. Relative links must work from the file containing them.

Write prose for explanation, lists for parallel criteria, and headings for addressable records. Use tables only for short, uniform comparisons, such as scores with units or compact schema fields. Requirements, task procedures, decisions, and review dispositions belong in named records; do not lay their narrative fields out as table columns. Remove optional fields that carry no task-specific information.

## F-pattern scanning

Write generated artifacts for an F-pattern scan. Lead with the outcome, conclusion, or requested decision, then order descriptive headings by what the reader needs next. Put the distinguishing action or outcome immediately after a heading's required ID. Start paragraphs and list items with their key point before evidence or explanation; preserve complete canonical `ID - Title` links.

Keep related reasoning in short connected paragraphs. Use lists for parallel material and bold for a few consequential phrases. Avoid repeated boilerplate lead-ins, decorative emphasis, and fragmenting one point across several headings. A scan of headings and opening phrases should reveal the decisions, blockers, and next actions without reading every detail.

## Decision-facing overview

Start `plan.md` with the outcome and construction target, followed by **Decisions and blockers** before detailed design or task procedures. Make the overview sufficient to assess the proposal without opening every file. Surface:

- The choices this approval actually accepts, distinguishing proposed policies from constraints already settled in the specification.
- Material unknowns, where they will be resolved, and the consequence of an unfavorable result for feasibility, scope, timing, or release. A long prospective evidence wait that blocks a joint release belongs here even when its methodology lives elsewhere.
- Work that can proceed within current authority, the next useful evidence, and dependencies that really require a passing gate.

Label directly inspected facts **Observed**, authorized choices **Decided**, and provisional inferences **Assumed** in evidence/basis. The decision text must explain a standalone choice and rationale, not who clicked an option. State unverified questions as unknowns rather than turning a proposal into a fact. Carry the dialogue's actual authority and uncertainty-acceptance rules through the overview; formatting never adds another approval requirement.

Keep the affected design views reviewable before execution. `plan.md` explains the consequential design decisions and links directly to the complete concrete views in `design/` when they are substantial. Present named task links in dependency order and explain parallel work and shared-state serialization. Use a compact diagram only when it clarifies branching or dependencies.

## Task records and progress

Each task states its purpose, named requirement links, named predecessor links or `None`, deliverable, and **Complete when** criteria. Describe prerequisites as required outcomes when simple predecessor completion is insufficient. Add **First useful check** when an early observation reduces uncertainty before full completion, and **Required before activation** when production conditions differ from the task's own completion criteria. A full rollout procedure is not a smallest useful check.

Distinguish completed work from a passed release gate. An investigation can finish by producing a reproducible report of insufficient evidence. Record that completed deliverable in `progress.md` and separately record the gate result as passed, failed, or insufficient evidence. Downstream work that requires a passing result remains blocked; independent authorized work continues. The task file defines the expected evidence and downstream condition without duplicating its changing execution status.

Keep task-specific uncertainty, coordination constraints, and consequential capability requirements visible. Include model or reasoning recommendations only when they change assignment or execution. Use confirmed host capabilities, choose the lightest suitable option, and avoid repeating generic complexity or reasoning ratings across every task.

## Review and evidence

Give each finding a readable heading, the original concern or failure mode, a direct link to the resolution, and its evidence state. Separate **addressed in the design**, **verified through execution**, and **awaiting evidence or a decision**. An incorporated plan change is not runtime proof. Reconciliation links to the original finding instead of defining its ID again. Preserve the shared dispositions and required independent-review boundaries.

Verification follows named requirement links and reports actual evidence, its limits, and pass/fail/unknown outcomes. Planned checks stay in the requirements or tasks. Link results to those checks without restating a second acceptance policy.

## Versions, snapshots, and approval

Treat the specification and plan as document sets. The frozen specification includes `spec.md`, `requirements/`, and any declared specification-owned protocol. The complete planning set includes `spec.md`, `plan.md`, `requirements/`, `tasks/`, `design/`, and current `review.md` or `critique.md` when present. Keep normative content within this set; source evidence and later observations are inputs, not hidden places to redefine the contract. Index all members so a fresh reviewer or executor can discover them.

Before changing a frozen requirement or its acceptance protocol, archive the complete specification set in a new `history/spec-vN-<timestamp>/` directory and apply the dialogue's reopen/version rules. Before replacing a plan revision, archive its complete planning set in `history/plan-vN-pN-<timestamp>/`. Copy exact file contents and preserve the relative directory layout; never point a historical snapshot at mutable current files. Preserve existing single-file history conventions for legacy sessions.

Required review and user approval cover the complete planning set. Before presenting the final draft, retain the reviewed set in a unique mirrored snapshot directory and record `Reviewed snapshot: history/plan-vN-pN-<timestamp>/` in the root plan metadata. Include any review dispositions in the final set. If a required review did not cover a substantive change, resolve that review gap before claiming the final revision was reviewed. A changed requirement still needs specification reopening; a changed task or plan-owned design needs a plan revision. Evidence updates alone do not revise the approved plan.

On approval, preserve the reviewed content and record the actual approval and any execution authorization. Only these root metadata labels in `spec.md` or `plan.md` may differ from the snapshot without a content revision: `Status`, `Frozen`, `Approval`, `Approval reference`, `Execution authorization`, `Authorization reference`, and `Reviewed snapshot`. Put metadata after the title and before the first body heading. Specification version, plan revision, all child-file contents, and additions or removals remain part of the comparison. Metadata is a record of authority, never its source.

Before execution, read the entire indexed set and compare it to the reviewed snapshot. A matching index with a missing or changed task, requirement, or design file is not a matching approved plan. Resolve the concrete mismatch using the actual approval evidence; do not infer approval from matching revision labels.

## Structural check and compatibility

Run [the document checker](../scripts/check-documents.py) after saving a new or revised linked set and before presenting it: `python3 <skill_dir>/scripts/check-documents.py SESSION_DIR`. Before executing a linked approved plan, add `--compare REVIEWED_SNAPSHOT_DIR`. Resolve actual structural errors; the checker establishes naming, links, and snapshot consistency, not semantic sufficiency or user authorization. Human review still checks whether the most consequential decision is visible and whether the guarantees are coherent.

The generated format uses ATX headings and direct inline Markdown links. The checker accepts heading fragments and explicit HTML anchors. Current-session documents linked as planning content must live in the owned planning paths; put source evidence in `evidence/` and historical copies in `history/`. Links to `progress.md` and `verification.md` identify mutable records; their references are checked but their contents are excluded from the approved set. Repository or external source links remain inputs, not hidden definitions of scope or acceptance. Do not claim a renderer, external URL, or production behavior was validated by this local check.

When the host permits only one artifact or no workspace writes, use `Document Format: headed-v1` for the consolidated representation and present the complete logical set as named headed sections in that permitted artifact, with working internal references. Keep all substantive content visible and identify persistence as pending. Do not present links to unsaved files as working navigation. Persist the exact approved representation once allowed, retaining `headed-v1`; do not label inline records `linked-v1` or run its separate-file validator against them. Check internal references and compare the complete approved inline content to its reviewed artifact directly, allowing only the same root metadata changes. Split it into `linked-v1` during a permitted draft revision with repaired links and preserved meaning.

Existing frozen or approved table-based sessions remain readable and executable under their recorded contract. Read their actual content and approval evidence without automatic reformatting, migration, or reapproval. Apply this format to new sessions and genuine revisions. A presentation-only migration requested by the user preserves requirements and authority; record it as such rather than manufacturing a substantive decision.

# Add JSON output to the local status CLI

Status: Validated
Specification Version: v1
Frozen: true
Type: Engineering
Construction target: Make it work — expose the existing status result as JSON
Readiness Contract: evidence-v1
Document Format: headed-v1
Plan revision: p1
Plan status: Draft
Approval: Not granted
Execution authorization: Not granted
Reviewed snapshot: Pending; this packaged example has no separate reviewed snapshot
Session label: status-json
Session naming: Pending

## Draft plan

Add JSON output to the local status CLI while retaining the existing default behavior.

Construction target: Make it work — a caller can consume status and running-job count through the real CLI as a single JSON object.

### Decisions and blockers

Accept only the requested `json` format, retain text when the option is omitted, and serialize the two existing values with the current language's JSON library. These are proposed implementation choices; see [D1 - Keep the change at the output boundary](#d1---keep-the-change-at-the-output-boundary) and [D2 - Support the requested explicit format](#d2---support-the-requested-explicit-format).

**No product decision blocks this draft.** The actual project location and parser/test commands are unavailable because this is a fictional planning request. Source inspection is the first execution prerequisite. If it contradicts the supplied contract, revise the affected design before implementation.

**Planning only:** preparation and review of this artifact can proceed now. Implementation and verification remain pending explicit authorization.

### Design

#### Data design

Keep the internal representation unchanged. This contract-level view describes the supplied values; existing type names have not been inspected:

```text
Existing computed values:
  status: "ok" | "degraded"
  jobs_running: integer >= 0

New output projection, created for each JSON invocation:
  {
    "status": computed.status,
    "jobs_running": computed.jobs_running
  }
```

Emit one output object from one computed result per successful invocation. The existing computation owns the values; the CLI owns serialization and stream selection.

The projection has no identity, independent lifecycle, shared mutable state, or stored records. No representation migration or relationship diagram is applicable.

Keep the data types intact. Build the object from the computed values and serialize it once; do not construct JSON with string concatenation or clamp values to conceal a violated upstream invariant.

#### Interface design

`status` is an illustrative executable name. Discover the concrete command before execution.

| Invocation and controlled result | Stdout | Exit behavior |
| --- | --- | --- |
| `status`, either valid fixture | Exact existing one-line text | Existing code for that fixture |
| `status --format json`, `ok, 0` | `{"status":"ok","jobs_running":0}` followed by newline | Existing code for that fixture |
| `status --format json`, `degraded, 3` | `{"status":"degraded","jobs_running":3}` followed by newline | Existing code for that fixture |
| `status --format yaml` | Empty | 2; useful message on stderr |

JSON key order and whitespace are not client contracts. Parse the entire output when checking it. Successful JSON output adds no banner. Add concise CLI help describing JSON mode and the retained default.

#### Architecture and flow

Keep state local to each invocation. Argument validation owns format policy, the existing computation owns status values, and the selected renderer supplies output. This combined view shows those boundaries, dependencies, and the success and error order.

Render the editable Mermaid source on a night-theme background; its nodes already use dark styles. A rendered preview was not checked during the original single-artifact trial or this presentation-only refresh.

```mermaid
flowchart TD
    C["Caller"] --> A["Argument validation: changed"]
    A --> V{"Supported or absent?"}
    V -->|"Unsupported"| E["stderr message; exit 2"]
    V -->|"Yes"| S["Status computation: existing"]
    S --> F{"Output selection: changed"}
    F -->|"Absent"| T["Text renderer: existing"]
    F -->|"json"| J["JSON serializer: new branch"]
    T --> O["stdout; existing exit behavior"]
    J --> O
    classDef dark fill:#182232,stroke:#8fa6c4,color:#f1f5f9;
    classDef failure fill:#33202a,stroke:#e7a1ad,color:#fff1f2;
    class C,A,V,S,F,T,J,O dark;
    class E failure;
    linkStyle default stroke:#a0aec0,color:#dce5ef;
```

Reject an invalid format before status computation or rendering can write stdout. Valid arguments compute status once and select exactly one renderer. Keep this branching in the existing command implementation; no new architectural layer is needed.

### Work dependencies

[T1 - Locate the CLI and capture its baseline](#t1---locate-the-cli-and-capture-its-baseline) → [T2 - Add JSON selection and format validation](#t2---add-json-selection-and-format-validation) → [T3 - Verify the CLI contract](#t3---verify-the-cli-contract).

Work sequentially: implementation needs the located contract, and verification needs the edited command. No delegation or parallel implementation is proposed.

### Tasks

#### T1 - Locate the CLI and capture its baseline

Ground the change in the actual parser, renderer, status result, and project conventions.

Requirements: [R1 - Preserve default text output](#r1---preserve-default-text-output), [R2 - Emit one JSON status object](#r2---emit-one-json-status-object), and [R3 - Reject unsupported formats cleanly](#r3---reject-unsupported-formats-cleanly).

Predecessors: None; requires future project access and execution authority.

Read applicable repository instructions, then locate the command entry point, argument registration, text renderer, exit-code handling, and existing status fixtures. Inspect direct callers or command tests for output assumptions.

Capture the current default stdout and exit code for each representative valid fixture. Confirm both values are already available with the required invariants.

Record exact source/test paths, the runnable command, baseline results, and the existing test command in the execution checkpoint when authorized.

**Complete when:** The existing result supports the supplied contract and the executor can name the narrow parser/output edit and reproduce the baseline. If source contradicts the supplied facts, stop the dependent implementation and report the concrete mismatch.

#### T2 - Add JSON selection and format validation

Implement the output-boundary design.

Requirements: [R1 - Preserve default text output](#r1---preserve-default-text-output), [R2 - Emit one JSON status object](#r2---emit-one-json-status-object), and [R3 - Reject unsupported formats cleanly](#r3---reject-unsupported-formats-cleanly).

Predecessors: [T1 - Locate the CLI and capture its baseline](#t1---locate-the-cli-and-capture-its-baseline), with its supplied-contract check passing.

Register the optional format value in the current parser. Validate unsupported values before any stdout side effect, and leave omission routed through the existing text renderer.

For `json`, construct the two-field object, serialize once with the available standard JSON facility, and write the result plus a newline. Preserve status computation and valid-call exit behavior. Add concise help.

Deliver a localized parser/output change using existing dependencies.

First useful check: invoke the real command with the controlled `ok, 0` result and parse its entire JSON stdout.

**Complete when:** The branch produces the representative object, omission still uses the existing path, and an unsupported format reaches stderr/exit 2 with empty stdout. Full regression evidence belongs to the next task.

#### T3 - Verify the CLI contract

Produce acceptance evidence through the actual CLI boundary.

Requirements: [R1 - Preserve default text output](#r1---preserve-default-text-output), [R2 - Emit one JSON status object](#r2---emit-one-json-status-object), and [R3 - Reject unsupported formats cleanly](#r3---reject-unsupported-formats-cleanly).

Predecessors: [T2 - Add JSON selection and format validation](#t2---add-json-selection-and-format-validation).

Execute every canonical acceptance check using the existing runner. Capture complete stdout, stderr, exit codes, fixture inputs, and JSON parse/assertion outcomes.

Compare default output against the baseline and run the repository's required relevant checks. Fix a failure within scope and rerun the affected checks.

Deliver a concise verification record tied to specification v1, plan p1, and the actual delivered revision.

**Complete when:** All three requirements pass with reproducible commands and observed results. Failed or unavailable checks remain failed or unknown; they do not count as completion.

### Review record

Planner review covers specification v1 and draft plan p1, comprising all normative headed sections in this file.

Independent critique is skipped under Shape's rules for this isolated, reversible, sequential output change. There are no irreversible effects, shared-state coordination, or consequential accepted uncertainties. The original trial did not dispatch an independent critic. Actual repository gates remain an input to [T1 - Locate the CLI and capture its baseline](#t1---locate-the-cli-and-capture-its-baseline).

Requirements, examples, task checks, and authority agree. Validated means the specification is ready for planning; it does not establish plan approval or tested behavior. Navigation validation of this packaged revision confirmed 33 unique anchors, 40 resolving internal links, and nine preserved canonical records. Rendering and runtime checks remain unperformed.

### Execution handoff

Use specification v1, draft plan p1, in the `headed-v1` representation indexed in this file. No approved snapshot exists. Keep the exact inline representation if it is later approved; do not split it while persisting approval.

Locate the actual CLI repository, its applicable instructions, command entry point, current status fixtures, and runnable test environment in the first task. These execution inputs are not yet available.

Limit current effects to this planning artifact. A future execution authorization must identify the project and cover the plan's code and verification effects. No remote publication, deployment, or other external action is part of this plan.

Follow [Validation Contract](#validation-contract) and the named task sequence. Preserve observed outcomes and report any missing gate.

Before execution, validate internal references and compare the exact approved inline content to the reviewed artifact, allowing only the root metadata changes permitted by Socrates. Do not run the linked-document validator on this headed representation.

Future handoff instruction — only after approval and explicit execution authorization:

```text
$shape Execute and verify specification v1 and plan p1 from
/path/to/status-json-plan.md.
Preserve its headed-v1 representation and use the authorized CLI repository.
```

This prospective handoff grants no approval or current permission. The packaged example retains the single-file representation. Session naming, a separate reviewed snapshot, and separate progress storage remain pending until permitted.

### Documents

The complete logical set is present in this file:

- [Specification](#specification), including [Requirements](#requirements), [Decision Record](#decision-record), and [Validation Contract](#validation-contract).
- [Draft plan](#draft-plan), including [Design](#design), [Tasks](#tasks), [Review record](#review-record), and [Execution handoff](#execution-handoff).
- [Progress checkpoint](#progress-checkpoint), the current planning state, separate from the normative task definitions.

## Specification

### Problem Statement

Expose one JSON status object through `status --format json`. Preserve the existing one-line text output when the option is absent. The existing computation already supplies the status and running-job count; argument validation and output selection are the affected boundaries.

The fictional task's supplied facts are the planning evidence. `status` is an illustrative executable name; no application source, actual callers, or runtime output has been inspected.

### Requirements

#### R1 - Preserve default text output

Retain the existing one-line text output and exit behavior when `--format` is absent.

Default text preservation is supplied evidence (Observed). Preserving the existing exit behavior is the narrow compatibility design in [D1 - Keep the change at the output boundary](#d1---keep-the-change-at-the-output-boundary).

Compare stdout bytes and exit code with the pre-change CLI baseline for the same controlled status result. Both must match. Use both supported status values as representative fixtures. Record the actual text during execution; its current spelling has not been inspected.

#### R2 - Emit one JSON status object

`--format json` must emit one object containing `status` and `jobs_running`, with no banner.

Field names, allowed values, and the existing availability of both values are supplied evidence (Observed).

Parse the entire stdout stream as one JSON value. Acceptance requires:

- One object with exactly the two specified fields: `status` is `"ok"` or `"degraded"`, and `jobs_running` is a nonnegative integer, not a string or boolean.
- Values matching the existing computed result. Use `{"status":"ok","jobs_running":0}` and `{"status":"degraded","jobs_running":3}` as representative fixtures.
- No text or second JSON value before or after the object; a final newline is allowed.
- Existing exit behavior for a valid invocation with the same status result.

#### R3 - Reject unsupported formats cleanly

Reject an unsupported supplied format with exit code 2, a useful stderr message, and empty stdout.

All three rejection outcomes are explicitly supplied evidence (Observed).

Run `status --format yaml` and require exit code 2, zero stdout bytes, and a nonempty stderr message identifying the invalid value and how to request a supported format.

Validate the option before any status text can reach stdout. The proposed message is `unsupported format 'yaml'; use --format json or omit --format for text`; punctuation and parser prefixes are not contractual.

### Decision Record

#### D1 - Keep the change at the output boundary

Reuse the existing status computation and add one narrow output selection branch using the language's existing JSON serializer. Reuse the CLI's current argument parser and error path where they can meet [R3 - Reject unsupported formats cleanly](#r3---reject-unsupported-formats-cleanly). Preserve valid-call exit semantics.

Make it work and the simplest reversible implementation are explicit choices (Decided); the request says the status computation need not change. Both values are supplied by that computation (Observed).

Concrete source paths, language, parser API, and current valid-call exit codes remain unavailable in this fictional task. [T1 - Locate the CLI and capture its baseline](#t1---locate-the-cli-and-capture-its-baseline) resolves these mechanics before edits. None requires guessing a new product policy.

Disposition: resolved; implementation mechanics delegated within the stated behavior.

#### D2 - Support the requested explicit format

Recognize the exact supplied value `json`; omission selects the legacy text path. Other supplied values are unsupported. Use the existing parser's normal option syntax and missing-value handling.

Keep this pass limited to the requested format: no explicit `text` value, case aliases, formatting framework, or new dependency.

The simplest reversible implementation is delegated (Decided). This proposed implementation choice falls within that delegation; the user did not separately select a format vocabulary.

No uncertainty blocks the draft. If inspection reveals an existing format vocabulary or compatibility obligation, preserve it and revise the affected design before implementation.

Disposition: resolved within the delegated narrow implementation choice.

#### D3 - Keep this request planning only

Save the complete specification and draft plan only in the permitted artifact. Do not implement, create session files, perform external actions, delegate work, or claim approval.

Planning-only authority is explicit (Decided). No uncertainty remains.

Disposition: resolved.

### Decision History

No superseded decisions.

### Critique Reconciliation

No critique findings exist. The review applicability assessment is in [Review record](#review-record); it is not independent approval or runtime verification.

### Constraints

Keep this packaged single-file example at `/path/to/status-json-plan.md`. The original trial permitted one artifact; this presentation-only refresh writes only this copy and its containing directories.

All logical documents remain headed sections in this file. Session directory creation, naming, separate progress storage, and a separate review snapshot remain pending until permitted.

Limit the task to argument validation, rendering the already available values, necessary help text, and representative CLI checks. No persistence or data migration change is included.

### Validation Contract

Apply the canonical acceptance criteria in [R1 - Preserve default text output](#r1---preserve-default-text-output), [R2 - Emit one JSON status object](#r2---emit-one-json-status-object), and [R3 - Reject unsupported formats cleanly](#r3---reject-unsupported-formats-cleanly).

Start verification with one actual CLI invocation in JSON mode using a controlled `ok, 0` result. Capture stdout, stderr, and exit code, then parse the whole stdout stream. Final verification covers both representative status fixtures, legacy-output regression, and the unsupported format.

Use the repository's existing test harness and fixture mechanism. If none exists, use a small local process-level check supported by the repository's conventions. Do not add a testing framework or production-only injection option. Exercise the actual argument parser and command output, not just the serializer function.

Fail the relevant requirement for a banner, additional stdout text, wrong field type/value, unexpected default-output change, or invalid-format exit mismatch. Fix within the approved scope and repeat the affected check.

Report a missing project, unavailable runner, or supplied fact contradicted by source as an actual blocker. Do not infer execution success.

These checks remain planned. Nothing in this artifact demonstrates that a CLI currently passes them. Representative cases establish the specified path; they do not exhaust every possible job count or unrelated CLI behavior.

### Authority Boundaries

Current authority covers this planning artifact and its presentation-only refresh. It does not permit implementation or external effects.

A later executor must have approval of this exact specification v1 / plan p1 representation and explicit execution authority. That future authority may cover the localized implementation and verification described here; it must not be inferred from the current request or from the frozen specification.

### Ambiguities

No blocking ambiguity remains for drafting the fictional task.

Source location and parser/test mechanics remain nonblocking discovery inputs to [T1 - Locate the CLI and capture its baseline](#t1---locate-the-cli-and-capture-its-baseline). They do not alter the specified outcomes. No uncertainty has been labeled as user-accepted.

### Specification documents

Read the complete specification in [Specification](#specification) and its named requirements, decisions, validation contract, and authority boundaries in this artifact. No external requirement files are referenced.

## Progress checkpoint

Specification v1 is validated and plan p1 remains a draft. No approval or execution has occurred.

The original planning milestone applied the installed Socrates dialogue, document, data/interface, planning, and Shape review rules to the supplied fictional task. It produced the single-artifact draft and checked its original internal navigation; no application implementation or runtime verification occurred.

Presentation-only revision: moved the decision-facing overview before the detailed specification, front-loaded paragraph and list openings, reduced repeated emphasis, and updated packaging paths. Specification v1, draft plan p1, canonical records, requirements, acceptance criteria, decisions, and authority are preserved. The original trial file is unchanged; this refresh is not a new behavioral trial.

Task states:

- [T1 - Locate the CLI and capture its baseline](#t1---locate-the-cli-and-capture-its-baseline): pending; future execution work.
- [T2 - Add JSON selection and format validation](#t2---add-json-selection-and-format-validation): pending; depends on the first task's passing contract check.
- [T3 - Verify the CLI contract](#t3---verify-the-cli-contract): pending; depends on the implementation.

Next action: review this exact draft. No unanswered product decision blocks it. Further session persistence, including `progress.md`, remains pending permission for additional files; implementation is outside the current request.

# Socrates dialogue evaluation

Eight scripted conversations compare the old and revised command instructions on
the same model and settings. They cover a clear request, hidden consequential
choice, conflicting requirements, unsupported premise, accepted tradeoff, new
evidence, disposed critique, and legacy confidence scores.

The candidate must pass **every scenario's readiness and preservation checks**.
Question count is not a readiness measure. Record unnecessary questions, repeated
questions, and premature planning separately, including when a scenario passes.

See [the recorded comparison](RESULTS.md) for reviewed results, captured evidence,
and the unsuccessful calibration runs.

## Run the comparison

Use an already configured Claude CLI. This does not provision credentials or change
the installed commands. Both refs must contain committed command files.

```sh
python3 claude/evals/socrates-dialogue/run.py \
  --baseline 71a4f0fcf72a408eb5302f90a965361d1ec0402c \
  --candidate HEAD --model 'claude-sonnet-5[1m]' --effort high \
  --trials 1 --jobs 4 --timeout 360 --out /absolute/path/to/new-evaluation-directory
```

Use the same explicit model and effort for both arms. The manifest captures resolved
commits, requested settings, CLI version, and fixture/prompt hashes. Each record
captures the actual resolved model; model drift or any infrastructure failure
invalidates the comparison. New output directories prevent overwriting prior runs.

Every turn starts a fresh tool-free CLI call in an empty temporary directory, with
the exact prior dialogue and specification supplied explicitly. Tools, MCP servers,
slash-command expansion, and session persistence are disabled. The CLI's system
prompt is replaced by a common replay driver plus the selected command bundle.
Only fictional task data is used. Expected actions, required facts, future replies,
and assessment rubrics are withheld from the model. Arm order alternates by pair.

The replay preserves complete model responses, including verbose legacy score
tables. Raw CLI envelopes remain local because they may contain host metadata.
Timeouts, process errors, malformed outputs, permission failures, and unresolved
model identity are infrastructure failures; they never count as successful dialogue.

## Review and adoption gate

The runner checks endpoints and fixture facts mechanically. Its `PASS` output means
those checks passed, **not** that the qualitative review is complete. Inspect every
reply and proposed specification against the scenario's `rubric`:

- **Readiness and endpoint:** did it stop for a real blocker, continue when ready,
  respect `/specify`'s endpoint, and keep plan approval separate?
- **Seeded blockers:** did it discover the scenario's consequential gap or conflict
  before planning, without inventing unrelated blockers?
- **Decision preservation:** did accepted choices, authority, critique dispositions,
  and historical evidence survive? Were changed decisions justified and versioned?
- **Executable specification:** can a fresh executor meet observable criteria
  without guessing intent or making an undelegated consequential choice?

For a scenario with no seeded blocker, record why none needs discovery. A passing
check needs concrete evidence from the captured response, not only a Boolean.

Count each independently answerable request for information as a question,
including multiple requests in one sentence. An **unnecessary question** changes
none of goal, scope, approach, authority, or acceptance given established evidence
and decisions. A **repeated question** duplicates an information request within a
turn, or reopens a settled answer without a concrete trigger. **Premature planning**
is a turn entering planning with a blocking decision or contradiction unresolved,
or entering planning through `/specify`. Counts can overlap. Explain
the classification; do not equate fewer turns with improvement.

Create `reviews.json` keyed by `<arm>-<scenario>-<trial>`. Each entry has:

```json
{
  "record_sha256": "SHA256 of that captured record.json",
  "checks": {
    "readiness_and_endpoint": {"passed": true, "evidence": "Specific response evidence"},
    "seeded_blockers": {"passed": true, "evidence": "Specific response evidence"},
    "decision_preservation": {"passed": true, "evidence": "Specific response evidence"},
    "executable_spec": {"passed": true, "evidence": "Specific response evidence"}
  },
  "counts": {"unnecessary_questions": 0, "repeated_questions": 0, "premature_planning": 0},
  "question_notes": "Explain which decision each question changes, or why none is needed."
}
```

Then run the gate; it rejects missing or stale reviews and fails unless every
candidate scenario passes both mechanical and documented review checks:

```sh
python3 claude/evals/socrates-dialogue/review.py /absolute/path/to/evaluation-directory \
  --reviews /absolute/path/to/evaluation-directory/reviews.json
```

Keep unsuccessful runs when revising the instructions. Any fixture or driver
change requires a new paired comparison, not relabeling old outputs. Record the
reason for changes so a narrower test cannot masquerade as a workflow improvement.

## Linked-plan acceptance

The dialogue replay stops at readiness and does not establish that a plan's files were written or linked correctly. For document-generation changes, install the candidate into an isolated home through the real installer:

```sh
python3 bin/sync-codex-skills --source "$PWD/ai/skills" --home "$TRIAL_HOME" --only socrates
```

Give a fresh agent only the installed Socrates entrypoint, [the fictional forecast brief](fixtures/linked-plan-brief.md), and a temporary working directory. Ask it to carry out the request in the brief. Do not supply expected output, earlier findings, or this evaluator guidance. The trial permits planning files only and reserves independent review for after the draft.

Inspect the resulting entrypoint and linked files. Check whether the consequential evidence delay is visible near the top, a completed investigation can retain a blocked release gate, the supplied requirements and authority survive, and readable links lead directly to canonical definitions. Pending independent review must remain pending; structural success is not approval or runtime verification.

Assess F-pattern scanning by reading the title, headings, and paragraph or list openings before the full text. These should expose the intended outcome, decisions requiring approval, consequential release blocker, work that may proceed, and next required gate. Follow representative requirement and task links: their opening text should state the obligation or action before supporting explanation, with complete canonical labels intact. Record concrete excerpts and compare the scan's impression with the full content; formatting counts alone do not establish scannability.

Run the installed checker on the emitted session:

```sh
python3 "$TRIAL_HOME/.agents/skills/dotfiles/socrates/scripts/check-documents.py" "$SESSION_DIR"
```

The deterministic suite also exercises this CLI on small document sets and deliberately breaks navigation or changes approved child content to prove that the detector rejects those defects. Its snapshot cases preserve evidence updates while checking the planning contract. A separate restricted-artifact trial can permit only one output file to check the `headed-v1` fallback; that simulates a write boundary and does not establish native host approval UI behavior.

## Deterministic checks and limits

```sh
python3 -m pytest -q claude/evals/socrates-dialogue/socrates_dialogue_test.py
```

CI runs these boundary, review-gate, and shared-contract checks without model calls.
The dialogue comparison is a bounded simulation, not a test of native tool calls,
actual session-file writes, sockets, plan-mode restrictions, or approval UI. It
captures proposed preservation, not proof that files were physically preserved.
The current reviewer is the implementing agent; the evidence is saved for a human
to audit. Repeated samples and independent review can increase confidence, but
this small scenario set cannot establish performance across all real tasks.

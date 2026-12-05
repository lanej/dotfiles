# Minimum effective testing

## Design the failure first

Failures must explain what went wrong in the output a maintainer actually receives. When designing a check, write the failure line you would want to read in CI. Name the operation, the expectation, and what was observed. If two inputs differ, identify their roles and show the smallest difference that explains the failure. Include a safe inspection or reproduction command when the next step would otherwise require reading the test. Give a repair command when the cause and remedy are known.

Use native comparison diagnostics when they explain the discrepancy. Add domain context to the assertion when the framework cannot infer it, and preserve the underlying error through wrappers.

Optimize the full iteration cycle: implementation, test execution, failure diagnosis, review, maintenance, and rework. Choose the smallest set of checks that provides useful confidence in the current change. Each test should earn its reading and maintenance cost; neither test count nor coverage percentage determines adequacy. Preserve repository requirements and retained behavior.

Protect observable outcomes through the real entrypoint where practical. Prefer a focused existing detector over another harness. Add unit checks for decisions that benefit from isolation; exercise real boundaries when compatibility or integration is the claim. Test doubles can protect orchestration but cannot establish that a real integration works. Scale coverage to the selected maturity, consequences, and uncertainty. TDD is optional unless the project requires it.

## Design the check

- **Name the promise and its consumer.** State what a pass would demonstrate about the change. For an external dependency, choose an operation the project relies on and exercise it through the real entrypoint. When a stale install, cached build, or second copy could satisfy the check, verify which artifact the consumer actually loaded.
- **Choose the comparison the promise requires.** Use byte equality when the consumer needs an exact copy. Use a caller-visible result when it needs working behavior. Ask which harmless change should still pass and which plausible defect should fail. If the assertion gives the wrong answer to either, revise it.
- **Give independent claims independent results.** A stale generated file and a broken runtime operation can need different fixes. Run both checks when their inputs are usable. When setup genuinely blocks one, report the failed prerequisite and identify the behavior that went untested.

Before adding a drift check, ask whether the consumer can use the authoritative source directly. When a separate copy serves a purpose, show which source governs it and how to inspect or refresh the copy.

## Try to disprove the check

When introducing a detector or changing its runner or reporting, choose one representative case. Before running it, state which valid input should pass, which single fault in the candidate should fail, and which facts a maintainer should be able to recover from the failure output.

| Claim | Observation that disproves it |
| --- | --- |
| The check detects the intended defect in the candidate. | The candidate changes while a stale copy stays valid and the check stays green, or an unrelated setup error accounts for the red result. |
| The assertion matches the contract. | An allowed variation fails, or a value the caller depends on changes and the check still passes. Choose the variation according to the contract. A whitespace edit is significant when exact bytes are promised. |
| The failure explains what happened. | A reader given only the normal CI failure cannot identify the operation, the expected and observed facts in their correct roles, or a reasonable next step. A filename, byte offset, or echoed test source can leave those questions unanswered. |
| The case can be reproduced and isolated. | The reported test selector or focused command cannot reproduce the same failure on the same inputs, or the case stays red after the fault is removed. A prerequisite failure leaves dependent behavior unverified. |

Check detection and explanation separately. For a diagnostic regression, try the known inadequate report with the same failing exit status. If it satisfies the acceptance criterion too, tighten the criterion. Where automation earns its cost, compare the facts in the emitted error and their roles across controlled inputs. Allow wording and formatting to vary. A passing trial supplies evidence for that case; an unexercised claim remains unverified.

## Run the checks

Run the affected checks after relevant changes. Broaden verification when a changed boundary, failure, or unresolved interaction justifies it. Do not repeat passing checks without a reason, mirror production logic in the oracle, or test private structure when an outcome suffices. Meaningful defects and independent expectations should drive assertions. Preserve useful counterexamples in the existing detector.

Optimize local verification for iteration speed. Avoid lengthy local test runs during the edit-and-check loop. Start with the smallest affected check that can expose the defect or verify the change, then run related tests while keeping selection tied to the changed behavior and its dependencies. Let CI run the full suite by default. Broaden local runs only for a concrete failure, risk, explicit project gate, or unavailable CI, and choose the narrowest scope that resolves the concern. Once relevant checks pass, rerun them only after a relevant edit or when new evidence requires it.

Keep local test timeouts tight for fast feedback, and allow longer timeouts in remote environments such as CI to resist flakes from slower runners and contention. Choose deadlines from the operation's expected duration and observed variability. For example, a fast operation might allow one second locally and thirty seconds in CI; these are illustrative values, not universal defaults. Do not lengthen timeouts to mask failures. Distinguish an operation's deadline from the total duration of a multi-step suite, and keep test deadlines separate from product timeouts.

Required current-stage profiles still apply at delivery; targeted local passes do not establish a full CI pass. Preserve explicit repository gates and their required execution locations.

Keep unavailable checks, mocked boundaries, local results, hosted CI, and real external observations distinct. A failed required check remains a failure or explicit limitation. Obtain independent review for complex interactions, concurrency, migrations, security-sensitive logic, or material uncertainty; simple mechanically verifiable edits need no separate dispatch. Reviewers do not recurse. Reassess material fixes and changed evidence.

Use task-owned inputs for sensitivity checks and restore only the change made for the trial. Read [verification lessons](verification-lessons.md) when designing sensitivity checks, accepting delegated evidence, or verifying integrations. Reuse the evidence until a change affects the claim or how its result is reported.

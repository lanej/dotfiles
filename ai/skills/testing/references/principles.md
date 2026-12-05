# Minimum effective testing

A test makes a claim about behavior someone relies on. Name the caller, the circumstances, and the observable outcome. A pass is evidence for that claim under the conditions exercised. A failure should give someone who did not write the test enough information to say which expectation the observation contradicted.

## Design the failure first

Failures must explain what went wrong. Before writing the assertion, describe a plausible failure in the caller's own terms. For example, a declined withdrawal must leave the account balance unchanged. A test that checks only the decline can pass even if money was debited. “Withdrawal declined, expected the balance to stay at $80, observed $60” tells the reader exactly which promise broke. Finding the line of code that caused the debit is a separate investigation.

Let the test name, case inputs, and native assertion output carry that meaning together. Supply the roles, units, or underlying error when the framework cannot infer them. Include a way to reproduce or inspect the discrepancy when the next step would otherwise require reconstructing the test.

## Choose what to observe

- **Use an independent expectation.** Derive the expected outcome from a rule, a worked example, or a relationship that must hold. Repeating the production calculation in the test can reproduce the same mistake on both sides.
- **Allow the implementation to change.** Compare what the caller depends on. A withdrawal test should survive a change to the order of private helper calls when the decision and balance are preserved. Exact bytes are appropriate when identical files are themselves the promise.
- **Exercise the boundary the claim depends on.** A controlled timeout can show how a caller handles that outcome. Real compatibility requires exercising the operation with the candidate dependency loaded. Design public interfaces so callers can observe meaningful distinctions, including errors that call for different responses.
- **Keep independent claims distinguishable.** A failed prerequisite can prevent an operation from running. Identify that prerequisite and say which behavior remains untested. Allow independent cases to run and be selected on their own.

Choose the smallest set of tests that gives useful confidence for the cost of writing, running, diagnosing, reviewing, and maintaining them. A case should earn its place by the defect it can expose. A test count or coverage percentage alone cannot answer that question. Isolate decisions that benefit from a focused example and prefer an existing check through the real entrypoint when the claim spans components. Scale coverage to the project's maturity, consequences, and uncertainty. Preserve required checks and retained behavior. TDD is optional unless the project requires it.

## Try to disprove the test design

When designing a test or changing how its failures reach readers, choose a representative case. Predict what someone should learn from it, then try to find a counterexample.

| Question | Evidence the design falls short |
| --- | --- |
| Would it catch a broken promise? | Introduce one plausible defect in the candidate. The test passes, or fails for an unrelated reason. |
| Does it allow a valid implementation? | Change something the contract permits while preserving the promised result. The test fails. |
| Can someone else explain the failure? | Give a reader unfamiliar with the test its ordinary failure output, including the case name. They have to open the test to tell what was attempted, what was expected, what actually happened, or where they could look next. |
| Can the reader reproduce the discrepancy? | Rerun the case with the same relevant inputs and conditions. It passes while the fault is present, fails for a different reason, or stays red after the single introduced fault is removed. For generated cases, preserve the counterexample or the information needed to replay it. |

Judge detection and explanation separately. A report containing only “assertion failed” can detect the same defect as a report that shows the balance changed. A criterion that accepts both cannot establish that a reader can explain the failure. If a diagnostic merits an automated regression test, check the facts and their roles while allowing the wording to vary. If setup never reaches the behavior, the trial leaves that claim untested.

## Run the checks

Run the affected checks after relevant changes. Broaden verification when a changed boundary, failure, or unresolved interaction justifies it. Do not repeat passing checks without a reason, mirror production logic in the oracle, or test private structure when an outcome suffices. Meaningful defects and independent expectations should drive assertions. Preserve useful counterexamples in the existing detector.

Optimize local verification for iteration speed. Avoid lengthy local test runs during the edit-and-check loop. Start with the smallest affected check that can expose the defect or verify the change, then run related tests while keeping selection tied to the changed behavior and its dependencies. Let CI run the full suite by default. Broaden local runs only for a concrete failure, risk, explicit project gate, or unavailable CI, and choose the narrowest scope that resolves the concern. Once relevant checks pass, rerun them only after a relevant edit or when new evidence requires it.

Keep local test timeouts tight for fast feedback, and allow longer timeouts in remote environments such as CI to resist flakes from slower runners and contention. Choose deadlines from the operation's expected duration and observed variability. For example, a fast operation might allow one second locally and thirty seconds in CI; these are illustrative values, not universal defaults. Do not lengthen timeouts to mask failures. Distinguish an operation's deadline from the total duration of a multi-step suite, and keep test deadlines separate from product timeouts.

Required current-stage profiles still apply at delivery; targeted local passes do not establish a full CI pass. Preserve explicit repository gates and their required execution locations.

Keep unavailable checks, mocked boundaries, local results, hosted CI, and real external observations distinct. A failed required check remains a failure or explicit limitation. Obtain independent review for complex interactions, concurrency, migrations, security-sensitive logic, or material uncertainty; simple mechanically verifiable edits need no separate dispatch. Reviewers do not recurse. Reassess material fixes and changed evidence.

Use task-owned inputs for sensitivity checks and restore only the change made for the trial. Read [verification lessons](verification-lessons.md) when designing sensitivity checks, accepting delegated evidence, or verifying integrations. Reuse the evidence until a change affects the claim or how its result is reported.

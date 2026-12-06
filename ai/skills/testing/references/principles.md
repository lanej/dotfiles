# Minimum effective testing

A test makes a claim about behavior someone relies on. Someone reading a passing test should be able to say what the caller can count on, under which conditions, and which observation supports that conclusion. **A maintainer must be able to understand a failure from its ordinary report alone, without reading the test or implementation.**

## Design the failure first

Failures must explain what went wrong. Before choosing an assertion, finish the sentence “This would be wrong if …” in terms the caller would recognize. Suppose a frozen account must decline a withdrawal and preserve the balance. It could return “declined” and still debit the account. That possibility tells you to observe both the decision and the balance after the call.

Write for the maintainer encountering that failure for the first time. Read just what the runner prints. Can you say what someone did, what they expected, and what actually happened, in terms the caller would recognize? Use the printed case name, relevant inputs, and a labeled comparison to supply whatever context the report needs. Label roles or units if the values are ambiguous. A balance falling from $80 to $60 after a decline gives the maintainer a place to start. Naming the faulty line or prescribing a repair requires further evidence.

**Use a Boolean assertion only when its failure exposes the condition being tested.** The test name and ordinary failure output together should tell the reader what was expected to be true or false, and what was observed. For a single condition, “after freezing the account, expected withdrawals enabled = false, observed true” can be enough. If several observations feed the predicate, preserve the ones needed to distinguish materially different failures. Compare the underlying values directly or report them with their roles. Use short identifiers for large values.

**Compose expectations when several observations describe one outcome.** RSpec’s `.and` keeps each matcher’s explanation. A failed clause can say what it expected and observed, and two failed clauses can explain both mismatches in one report. A labeled comparison of the result’s fields can do the same. Exercise the operation once. Make two related properties wrong together and read the ordinary failure: can you name both discrepancies without a rerun? Keep prerequisite checks separate when later observations depend on their success.

Match the verb in the message to what the test observed. A record collected across several actions tells you what appeared in that record. Attributing it to one action requires evidence from that action. Preserve the existing pass/fail rule when repairing a message. If the observation is too broad to establish the intended claim, report that as a separate test-design finding.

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
| Can someone else explain the failure? | Give a reader unfamiliar with the test its ordinary failure output, including the case name. Ask them to describe the scenario, expected behavior, and observed discrepancy in their own words. If they need source code to answer any of these, the report fails this check. They can open the code afterward to investigate the cause. |
| Can the reader reproduce the discrepancy? | Rerun the case with the same relevant inputs and conditions. It passes while the fault is present, fails for a different reason, or stays red after the single introduced fault is removed. For generated cases, preserve the counterexample or the information needed to replay it. |

When auditing existing tests, look for comparisons reduced to a Boolean before the assertion framework sees the operands. Identify which operands or observations survive in the message and in the runner's failure report. Recognize the assertion API before flagging a compound expression. A matcher chain can carry each child’s explanation through to the reporter. For unfamiliar custom matchers, inspect a representative failure. Trace a concrete value from the check into a printed operand, a diff, or the message. If a test compares two status codes and its failure prints only the received code, the analyzer can point to the missing expected value. Apply this reasoning to the project's assertion API and runner. A clean audit still leaves the reader check above.

Check one report on its own first. Even a unique message such as `observed A17` can leave the reader guessing what happened. When two failures require different investigations, also check whether the reports reveal the fact that distinguishes them. If the distinguishing fact and message construction are known, predict what each failure would say. A fixed message shared by both cases cannot communicate that distinction on its own. Account for any additional values the runner reports. Run the cases when execution is needed to verify those values, how the runner presents them, or which cases are reachable. If both reports hide the distinction, the diagnostic fails this check. Different timestamps or line numbers can make the reports different without explaining either failure. Keep a regression test when the diagnostic earns that protection. A setup failure that prevents the assertion from running leaves it untested.

## Run the checks

Run the affected checks after relevant changes. Broaden verification when a changed boundary, failure, or unresolved interaction justifies it. Do not repeat passing checks without a reason, mirror production logic in the oracle, or test private structure when an outcome suffices. Meaningful defects and independent expectations should drive assertions. Preserve useful counterexamples in the existing detector.

Optimize local verification for iteration speed. Avoid lengthy local test runs during the edit-and-check loop. Start with the smallest affected check that can expose the defect or verify the change, then run related tests while keeping selection tied to the changed behavior and its dependencies. Let CI run the full suite by default. Broaden local runs only for a concrete failure, risk, explicit project gate, or unavailable CI, and choose the narrowest scope that resolves the concern. Once relevant checks pass, rerun them only after a relevant edit or when new evidence requires it.

Keep local test timeouts tight for fast feedback, and allow longer timeouts in remote environments such as CI to resist flakes from slower runners and contention. Choose deadlines from the operation's expected duration and observed variability. For example, a fast operation might allow one second locally and thirty seconds in CI; these are illustrative values, not universal defaults. Do not lengthen timeouts to mask failures. Distinguish an operation's deadline from the total duration of a multi-step suite, and keep test deadlines separate from product timeouts.

Required current-stage profiles still apply at delivery; targeted local passes do not establish a full CI pass. Preserve explicit repository gates and their required execution locations.

Keep unavailable checks, mocked boundaries, local results, hosted CI, and real external observations distinct. A failed required check remains a failure or explicit limitation. Obtain independent review for complex interactions, concurrency, migrations, security-sensitive logic, or material uncertainty; simple mechanically verifiable edits need no separate dispatch. Reviewers do not recurse. Reassess material fixes and changed evidence.

Use task-owned inputs for sensitivity checks and restore only the change made for the trial. Read [verification lessons](verification-lessons.md) when designing sensitivity checks, accepting delegated evidence, or verifying integrations. Reuse the evidence until a change affects the claim or how its result is reported.

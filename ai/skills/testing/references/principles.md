# Minimum effective testing

Optimize the full iteration cycle: implementation, test execution, failure diagnosis, review, maintenance, and rework. Choose the smallest set of checks that provides useful confidence in the current change. Each test should earn its reading and maintenance cost; neither test count nor coverage percentage determines adequacy. Preserve repository requirements and retained behavior.

Protect observable outcomes through the real entrypoint where practical. Prefer a focused existing detector over another harness. Add unit checks for decisions that benefit from isolation; exercise real boundaries when compatibility or integration is the claim. Test doubles can protect orchestration but cannot establish that a real integration works. Scale coverage to the selected maturity, consequences, and uncertainty. TDD is optional unless the project requires it.

## Design the check

- **Name the promise and its consumer.** State what a pass would demonstrate about the change. For an external dependency, choose an operation the project relies on and exercise it through the real entrypoint. When a stale install, cached build, or second copy could satisfy the check, verify which artifact the consumer actually loaded.
- **Choose the comparison the promise requires.** Use byte equality when the consumer needs an exact copy. Use a caller-visible result when it needs working behavior. Ask which harmless change should still pass and which plausible defect should fail. If the assertion gives the wrong answer to either, revise it.
- **Give independent claims independent results.** A stale generated file and a broken runtime operation can need different fixes. Run both checks when their inputs are usable. When setup genuinely blocks one, report the failed prerequisite and identify the behavior that went untested.

Failures must explain what went wrong in CLI output. Name the operation, the expected and observed values, and enough context to act. Before adding a drift check, ask whether the consumer can use the authoritative source directly. If a separate copy serves a purpose, identify its source, destination, meaningful difference, and supported refresh command if one exists. For a boundary failure, show the operation and underlying error so the maintainer can reproduce or investigate it. Assign a cause only as far as the evidence supports. Prefer the existing framework's assertion output when it carries those details.

## Run the checks

Run the affected checks after relevant changes. Broaden verification when a changed boundary, failure, or unresolved interaction justifies it. Do not repeat passing checks without a reason, mirror production logic in the oracle, or test private structure when an outcome suffices. Meaningful defects and independent expectations should drive assertions. Preserve useful counterexamples in the existing detector.

Optimize local verification for iteration speed. Avoid lengthy local test runs during the edit-and-check loop. Start with the smallest affected check that can expose the defect or verify the change, then run related tests while keeping selection tied to the changed behavior and its dependencies. Let CI run the full suite by default. Broaden local runs only for a concrete failure, risk, explicit project gate, or unavailable CI, and choose the narrowest scope that resolves the concern. Once relevant checks pass, rerun them only after a relevant edit or when new evidence requires it.

Keep local test timeouts tight for fast feedback, and allow longer timeouts in remote environments such as CI to resist flakes from slower runners and contention. Choose deadlines from the operation's expected duration and observed variability. For example, a fast operation might allow one second locally and thirty seconds in CI; these are illustrative values, not universal defaults. Do not lengthen timeouts to mask failures. Distinguish an operation's deadline from the total duration of a multi-step suite, and keep test deadlines separate from product timeouts.

Required current-stage profiles still apply at delivery; targeted local passes do not establish a full CI pass. Preserve explicit repository gates and their required execution locations.

Keep unavailable checks, mocked boundaries, local results, hosted CI, and real external observations distinct. A failed required check remains a failure or explicit limitation. Obtain independent review for complex interactions, concurrency, migrations, security-sensitive logic, or material uncertainty; simple mechanically verifiable edits need no separate dispatch. Reviewers do not recurse. Reassess material fixes and changed evidence.

Establish a new detector's sensitivity once with a task-owned input and restore only that mutation. Do not reset someone else's changes, use a shared stash, or mutate unrelated source. Read [verification lessons](verification-lessons.md) when designing sensitivity checks, accepting delegated evidence, or verifying integrations. Avoid redundant tests and speculative infrastructure that slow future changes without adding useful confidence.

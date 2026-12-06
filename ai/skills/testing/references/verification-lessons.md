# Software verification lessons

Apply the project lifecycle policy and the task’s acceptance contract; these incidents do not add unconditional gates. Use host-specific tools only when available.

### A lockfile failure that printed only a path

A dependency PR updated the Python profile's canonical lockfile. CI installed its tools from a separate repository copy, then ran a script directly with Python. Its assertion printed `AssertionError: .python-quality/uv.lock`. Replaying that failure detected drift but left the package and both versions unknown to a reader of the report. The revised check identified the roles of the two inputs and showed the relevant difference. Excerpts from the replay follow. [Dependency change](https://github.com/lanej/dotfiles/pull/518/files) · [Failed step](https://github.com/lanej/dotfiles/actions/runs/47453425414/job/145460741403#step:6:1)

```text
  observed (repository copy): .python-quality/uv.lock
  expected (canonical): ai/skills/python/assets/uv.lock
  inspect from the repository root: diff -u .python-quality/uv.lock ai/skills/python/assets/uv.lock

 name = "filelock"
-version = "4.2.10"
+version = "4.3.0"
```

Apply the same diagnostic criterion to the original and revised reports. A criterion that accepts the original filename alone cannot detect this regression. A second fault can test the comparison itself: leave the version fixed and change only an artifact hash. The copy check must still fail because it promises exact bytes. Restore matching files and the same focused command must pass. Dependency compatibility needs its own consumer operation with the candidate installed.

### A replay assertion that hid which images appeared

Studio reopens an earlier Markdown read after switching projects. Both projects have `reports/assets/dashboard.png` with different contents. The test expects to find only the original project's image in the terminal replay. Its message, `Retained read displayed an image from the new cwd`, names a conclusion. The ordinary assertion output shows only `false` and `true`. The preceding wait and failed assertion together establish that the new project's image data appeared somewhere in the replay. They leave open whether the original image also appeared and which action emitted either image. [Failing step](https://github.com/lanej/studio/actions/runs/47582359274/job/145869506615#step:11:1) · [Assertion at the tested revision](https://github.com/lanej/studio/blob/ee7615a0cb6c47889322e4cd1e4749a3953d39f5/acceptance/markdown-images.ts#L448-L477)

A standalone report for the hypothetical case where both images appeared could read:

```text
Reopened reports/release.md after switching to the second project.
Expected dashboard image in terminal output: original project only.
Dashboard images observed in terminal output since session start: original project and second project.
```

Give just these lines to someone unfamiliar with the test. They should be able to explain the discrepancy and identify the observation period. The original run left open which of the following occurred.

| Expected after reopening the earlier read | Image data in the replay | What the message should let a reader say |
| --- | --- | --- |
| Original project's dashboard only | New project's dashboard only | The new project's dashboard appeared. The expected dashboard was missing. |
| Original project's dashboard only | Both dashboards | The expected dashboard appeared along with the new project's dashboard. |

### Closing a verification gap without touching a port you don't own
When mandatory browser/e2e verification is blocked because the project's fixed dev ports are legitimately held by another live worktree/session, don't kill it and don't skip the verification — confirm ownership (`lsof -p <pid> -a -d cwd`), then stand up your own instance on alternate ports (adjusting a dev-proxy target if needed to reach the alternate port), run the verification against it, and revert any temporary config edit before finishing (confirm `git status`/`git diff` clean). This resolves the tension between "never touch a process you didn't spawn" and "a plan's verification step isn't optional" without weakening either. (detail: memory "project_alternate_port_verification_instance")

### Detector sensitivity checks

When assigning a mutation check, include the constraint in the brief: modify only task-owned inputs, undo only the exact mutation, and stay in the assigned directory. Never use Git checkout, restore, or reset as a shortcut for breaking or restoring the implementation. Verify the original working state remains intact afterward.

### Hook diagnostics
"Cannot find module"/missing-file diagnostics from a `PreToolUse` hook can be stale or wrong in concurrent multi-worktree/multi-session setups. Verify against disk and a real build/test run before treating one as a real problem. (detail: memory "feedback_hook_diagnostic_unreliable")

- **Refactor output**: verify a dynamic replacement source produces the same keys/values as the hardcoded value it replaces. (detail: memory "feedback_refactor_output_verification")

- **Changes across boundaries**: check affected syntax/imports and exercise the real integration when changed behavior or unresolved wiring risk warrants it. Select checks by consequences and uncertainty rather than file count. (detail: memory "feedback_multifile_refactor_verification")

- **Architectural pivots mid-session**: independently re-run whatever check confirmed the pre-pivot feature worked — a sub-agent's "expected blocker" framing isn't a substitute. (detail: memory "feedback_architectural_pivot_verification")

- **Full-stack features**: passing frontend and backend tests separately doesn't confirm they're wired together — verify the real network call fires end-to-end. (detail: memory "project_fraud_detection_mock_data_regression")

- **Parallel frontend/backend dispatch**: pin the exact response contract (field names, casing, types) as a literal in *both* briefs before dispatching — don't let each side invent its own assumption independently. A `curl`/raw-JSON check of the backend's output does not verify a frontend's interpretation of it; that's a distinct rendering-layer seam a JSON-only check cannot see. Concrete instance: a backend agent returned camelCase fields, a frontend agent independently guessed snake_case for both its mock fixture and its rendering code, and every field silently resolved to `undefined` — passed a live `curl` check, only caught by the user reporting the page looked empty. (detail: memory "feedback_parallel_dispatch_contract_mismatch")

### Playwright reusing a stale cached JS bundle across rebuilds
A live-verification loop that rebuilds a frontend (`pnpm run build`), restarts its backend server, then re-`browser_navigate`s the *same* Playwright page to the *same* URL can silently serve the browser's cached previous-build bundle instead of the fresh one — a plain `page.goto` doesn't guarantee a cache-busting reload, and content-hashed filenames (`index-<hash>.js`) only help if the browser actually re-requests `index.html` to learn the new hash. Confirmed 2026-09-22 (`usps-local-route-detection`): after a real feature landed and was independently verified (tests/lint/build/tarball all green), a live click-through showed no trace of the new UI — nearly reported as a bug — until `document.querySelectorAll('script[src]')` showed the loaded script hash didn't match the just-built `dist/assets/` filename. Fix: after any rebuild, verify the loaded bundle's actual script-tag URL against the fresh build output before trusting what renders; if stale, navigate to a cache-busted URL (`?cachebust=<timestamp>`) rather than assuming the feature is broken. (detail: memory "feedback_playwright_stale_bundle_cache")

- **Dockerfile COPY check**: adding a new source directory needs a matching `COPY <newdir>/ <newdir>/` line, or it's silently absent from the image until a runtime `FileNotFoundError`.

- **Cross-task bug-class propagation**: when an implementer or reviewer reports a bug traceable to a repeatable code pattern (a CSS rule shape, a hook usage, a duplicated helper), grep every other still-untouched target for that same pattern before dispatching the next task — don't rely on each subsequent task to independently rediscover it, and don't wait for the final whole-branch review to be the only backstop. This applies just as much to a solo single-session fix with no sub-agents involved: after fixing a bug traceable to a repeatable pattern (e.g. a specific API misuse), grep the whole repo for that pattern before calling the fix "done" — one bad call site is evidence of a class, not an isolated incident. Confirmed by a same-session recurrence: a stale-metadata bug in a BigQuery MCP client (`job.metadata` never refreshed by `getQueryResults()`) was fixed twice independently before a `/reflection` pass found and fixed a third live occurrence via a repo-wide grep that the original fix skipped. (detail: memory "feedback_proactive_cross_target_bug_class_grep"; bigquery-repo incident in memory "project_stale_job_metadata_bugclass")

- **Implementer briefs need explicit verification-evidence rules**: asking for "the command, and the output" without "raw," "verbatim," "unedited," or "paste" lets an implementer summarize a passing run ("87 warnings; output truncated") — a literal-but-wrong reading, not disobedience. Recurred 5x in one plan (`turborepo-setup`: Tasks 2, 2b, 3, 3b), each caught by review and costing a report-only fix round even though every underlying number turned out accurate. Same fix shape as the git-staging entry above: add "paste real, unedited terminal output for every verification claim — not a restated count, not a truncated summary, not an inferred 'no output means success'" explicitly to every implementer dispatch's prompt text. (detail: memory "feedback_sdd_implementer_evidentiary_rigor_gap")

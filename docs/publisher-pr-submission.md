# PR publication through Publisher

This workflow applies only to repositories that select it. `source-code setup` installs the repository publication skill selected by the project profile. Curated selections and saved profiles retain their choices. The project skill initializes the local Publisher contract and drafting instructions when needed. Generic workstation Git and PR instructions do not require Publisher; the optional submission hook acts only in repositories containing `.publisher/pr-contract.json` or its legacy `.octo/pr-contract.json` counterpart.

The calling agent writes the title and description. Publisher installs local writing guidance, validates declared format rules, accepts a durable request, and publishes the submitted draft. It does not generate, rewrite, or semantically judge the description. Publication runs without the Publisher daemon. Publisher enrolls the published PR by default when it can identify the calling Codex thread.

## Prepare and validate

For a legacy checkout, preserve and move its `.octo` directory to `.publisher` before initialization. If both directories exist, inspect and reconcile them without overwriting authored content. Run `publisher pr init` in the repository. Publisher preserves existing templates and authored instructions, installs `.agents/skills/pr-description/SKILL.md`, and records the selected template and mechanical rules in `.publisher/pr-contract.json`. If several templates exist, choose one with `--template PATH`. Read that skill, the selected template, and the applicable repository contribution/development guidance before drafting.

Optionally run `publisher pr init --derive` or `publisher pr guidance refresh` to derive concise advisory guidance from bounded repository signal files and recent merged PRs. Choose `--sample-remote origin|upstream` and at most 20 samples with `--sample-count N`. Derivation may invoke one model; validation and submission never do. Historical medians and proposed rules remain advisory in `.publisher/pr-style.json`; only rules explicitly configured in the active format contract block publication.

Assess complexity from the actual diff and use only the detail a reviewer needs. PR Flow can provide evidence for an existing PR or revision; its current analysis interface requires a PR URL, so it is not a prerequisite for creating one. Do not turn a complexity assessment into a mandatory schema or word-count gate.

Write a finished description file, then run:

```sh
publisher pr validate --title 'feat: explain the outcome' --body-file description.md
```

Validation is offline: it does not contact GitHub, create a receipt, or start a worker. Empty drafts, invalid title lines, unfilled Publisher template prompts, and violations of explicitly declared mechanical rules fail immediately with a short fix list. The agent owns factual accuracy, evidence, authorization, and semantic compliance with repository instructions. No separate drafting agent or process attestation is required.

## Submit and inspect

Commit and push the intended branch, then submit the exact finished draft when the user has authorized publication:

```sh
publisher pr publish --title 'feat: explain the outcome' --body-file description.md
publisher publication show REQUEST_ID
```

Invalid drafts exit nonzero before acceptance. A valid request is saved before Publisher returns a small pending receipt. Pending means accepted locally for publication; it does not mean GitHub accepted the PR. The short-lived publisher revalidates the contract and pushed revision, then records `published` with a URL, a known `failed` result, or `uncertain` when a remote effect cannot be confirmed.

Use `publisher publication retry REQUEST_ID` to retry pre-publication failures or reconcile an uncertain create. Reuse the existing receipt after a timeout rather than submitting another request. A hidden marker binds recovery to the frozen title, body, repository, head, and base; Publisher refuses to overwrite an unrelated PR. Purpose-only requests and legacy intent files receive migration guidance instead of starting analysis/writer jobs. Historical records remain inspectable.

Publisher uses `--thread-id SESSION` when supplied and otherwise checks `CODEX_THREAD_ID`. Use `--no-track` to opt out or `--track` to require a supported identity. Receipts report `tracking` separately from publication state. If a published receipt reports `tracking: unavailable`, use `publisher publication retry REQUEST_ID` to retry enrollment for the existing PR. Existing PR title/body revisions use the same local drafting and validation guidance, followed by the review platform's update command and verification of the saved result.

Inspect the published title, rendered body, head/base, links, and any included images before reporting publication as verified. Creating a PR does not authorize merging it.

## Request a dotfiles review

Dotfiles opts into Publisher’s default review levels through `.publisher/review-intake.json`. Publisher checks the saved description when you request independent review of a tracked public draft. The GitHub template guides authors. Creating a PR alone neither requests a review nor enforces the review plan.

Fetch the target and plan against the pushed commit. Use the actual target branch if it differs from `master`.

```sh
git fetch origin master
publisher pr plan --base origin/master --head HEAD > briefing.json
```

Copy the briefing’s `assessment` into `assessment.json`. Read the pinned diff and add findings using `assessmentSchema`. Cite committed lines, describe the impact and reach, and include unresolved questions. Keep these working files outside the commit.

```sh
publisher pr plan --base origin/master --head HEAD --assessment assessment.json
publisher pr plan --base origin/master --head HEAD --assessment assessment.json --body-file description.md
```

Use the first plan’s `descriptionTemplate` to write the outcome and requested evidence. Keep its hidden markers. Resolve any `descriptionCheck` findings from the second command, validate the finished description, and save it on the draft. For a new PR, add `--draft --track` to the publication command above.

With the Producer review service running, supply its socket and a unique request ID. Reuse the ID to recover a lost response. Check the completed review against the pushed head before marking the PR ready.

```sh
publisher review request "$PR_URL" --producer-socket "$SOCKET" --request-id "$REQUEST_ID" --assessment assessment.json
publisher review status "$REVIEW_ID" --producer-socket "$SOCKET" --full
```

If either commit or the target policy changes, regenerate the assessment and request a fresh review with a new ID.

## Hook integration

The optional Codex submission hook translates supported standalone `gh pr create` commands to `publisher pr publish`, preserving the caller's completed title and body. It supplies actual Codex session context for default tracking and never treats the draft as input to a separate writer. Unsupported flags and retired `gh-pr-create-from` calls return concise migration instructions.

Enable the hook with `make codex-publisher-hook`, then review/trust it through the host's native Hooks interface. Run publication separately from pipelines, redirections, variable expansion, or compound commands. Installation preserves other hooks and native trust; it does not grant publication authority or contain arbitrary shell execution. Remove only this adapter with `python3 bin/codex-publisher-submit --uninstall`.

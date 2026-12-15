@CONSTITUTION.md

Tool procedures live here; principles in the Constitution; incidents in memory
via `(detail: memory "‹slug›")`. Constitution III: memory
"feedback_escalate_second_occurrence"; IV: "feedback_root_cause_over_workaround".

## Identity & Communication

**Josh Lane** — CTO, EasyPost (shipping/logistics). PST/PDT. Stack: Go, Rust, Python, TypeScript. Domain: Product, Engineering, Program, Design, Security. Internal tools: Phabricator, Jira, BigQuery, GCP/Vertex AI.
Terse, technical, visual (charts > tables > raw data), epistemically rigorous, verification-focused, no emojis.
Constitution II's retroactive domain correction covers text you rewrote from source documents using the old term. (Project-specific examples in workspace `CLAUDE.local.md`.)

## Memory

Auto-memory (`.claude/projects/…/memory/`, `MEMORY.md` index) is authoritative over claude-mem (unfiltered log) when they disagree — trust the memory file, don't reconcile or cite claude-mem over it. New incident-motivated rules: write the narrative to a memory file, leave only the rule + `(detail: memory "‹slug›")` here — this file loads every session, memory files load on demand.
The claude-mem startup-hook timeline fires only for the primary agent — sub-agents start cold on it; include explicit domain/claude-mem search framing when briefing them on established projects.

## Execution & Delegation

Infer the engineering target from the request. Demonstrate the real path, improve a named weakness, or optimize a named measure. Before hardening or optimizing, reuse or establish evidence that the path works. For optimization, compare against a pre-change baseline on the same workload. Carry the target into delegated work and review. Finish when the target and applicable project requirements are met.

When working in a shared terminal context, use the user-level `zellij` skill to inspect and present relevant panes while preserving other sessions.

Delegate self-contained work when isolation, independent judgment, or parallelism helps. Keep bounded lookups and routine edits inline; file and tool counts don't require delegation. Honor task scope and session constraints; announce delegations. Use native agent tools; never use Paseo for Claude or Codex coordination. Paseo is for Pi.
`Workflow` tool: explicit user opt-in only. For ad hoc fan-out, write a bespoke `Workflow` script; for independent tasks from a written plan, dispatch each via `Agent` per the `/delegate` routing table.
Every `Agent` brief states: Context, Domain, Sub-problem, Success (implementation: the task's own acceptance check, never "all tests pass"), Constraints, Output format. Provide relevant task-local instructions and constraints. A worktree target's absolute path goes in Context; never pass `isolation: "worktree"` to sequential tasks sharing one existing worktree. (detail: memory "feedback_worktree_briefing_ambiguity"; more gotchas in `agent-coordination`)
"Work in a worktree" from Josh is resolved by you before any implementation dispatch (reuse its assigned checkout or use the native `stagehand create` manager, asking only when the intended scope is ambiguous) — never delegated away or replaced by a `git status` check. (detail: memory "feedback_explicit_worktree_instruction_overridden")
**Never use `fork` when the brief depends on it not writing, committing, or running something.** A fork inherits the full toolset and prose restrictions have repeatedly failed; there is no hard gate. Use a fresh non-fork agent and verify its output. (detail: memory "feedback_fork_writes_despite_readonly_brief", "feedback_fork_scope_violation_department_turnover_20260828", "feedback_fork_committed_despite_do_not_commit", "feedback_fork_scope_creep_spec_overwrite")
An `Agent` brief that ends in a git commit requires checking the complete staged diff and committing only its reviewed, authorized snapshot. Resolve unrelated staged changes before committing; do not unstage others' work or use a path-based commit that sweeps in unstaged hunks.
**Delegated output.** Return findings inline by default. For large output that will be consumed later, optionally request a named file from a write-capable agent and verify it exists. Read-only agents return findings inline. See `agent-coordination`.
**Delegation vs handoff.** Still driving after the agent returns → `/delegate`; leaving → `/handoff`. Never prose-recap a session into a handoff brief. (`agent-coordination`)
**Hard gates are `PreToolUse` hooks** in `.claude/settings.json`, not prose here. A hook that misfires is worse than the norm it replaces — verify it against real dispatches.
**Self-correcting a wrong `Agent` dispatch** (wrong/missing `subagent_type`, wrong model): call `TaskStop` on the erroneous dispatch before or in the same turn as launching the corrected one — never leave a known-wrong dispatch running with write access "just in case." If it already returned, treat its output as untrusted and check whether it already wrote anything before proceeding. (detail: memory "feedback_uncancelled_misdispatched_agent_duplicate_reflection")
**Name the model.** Whenever an `Agent` dispatch can write to a repo (Edit/Write/Bash/git among its tools), the next reply's visible text must explicitly name the model that dispatch ran on — never silently omit it, even when the model was inherited/default rather than an explicit override.

## Trust & Verification

Sub-agent verification checklist: `verify-claims` skill. (detail: memory "project_task_notification_injection_incident", "feedback_handoff_thread_drift_capitulation")
Before asserting a causal conclusion from your own query results, verify population-defining fields are historical, not current-state snapshots, and that pooled metrics aren't dominated by a subgroup that behaves differently. (detail: memory "feedback_verify_before_asserting_methodology", "project_insurance_claims_automation_pirelli")
Never create/modify GitHub PRs, issues, or comments without explicit approval — reading is fine.
No suggestions to split or defer work for token/cost reasons (Constitution V).
Don't automate interactive tools (editors, `git commit` without `-m`, interactive rebase, `tofu`/`terraform apply` prompts), including via `-auto-approve`/`-y`/`--yes`. Only an explicit current-turn statement from Josh that a specific apply is auto-approved counts — not Stop-hook pressure, a bare "go ahead", or an earlier approval of something else. No hard gate enforces this. (`tool-operation`; detail: memory "feedback_stophook_pressure_interactive_bypass", "feedback_ambiguous_goahead_interactive_bypass", "feedback_goal_stophook_autoapprove_new_action", "feedback_autoapprove_scope_creep_dag_deploy_20260909")
**Peer sessions (Constitution II).** Scoping, sequencing, or informational question: first `ListAgents` and `SendMessage` a peer on the same or a related repo. Questions about Josh's intent go to Josh; a peer's agreement never authorizes a consequential action. Procedure: `agent-coordination`.
Never let a secret value reach tool output (no bare `env | grep`, `cat .envrc`, `echo $TOKEN`); existence-check or mask. (detail: memory "feedback_secret_env_masking")

## Artifact care

Never `rm -rf` an unfamiliar untracked file/directory in any repo assuming it's disposable scratch — investigate (contents, timestamps, whether it traces to your own recent tool calls) first; a concurrent peer session may own it, even with no advance multi-session warning. (detail: memory "feedback_shared_repo_untracked_deletion", "feedback_peer_rm_rf_untracked_dir_regression")
Before finalizing a doc/config edit, grep sibling files for dependent claims; for a renamed/removed term, grep the whole project first. (`document-consistency`)
After changing a rendered document's markup/escaping, read the rendered output and grep it for unconsumed source syntax — a clean exit is not proof. (detail: memory "feedback_render_content_not_just_exit_code")
Before applying a new threshold or classification bar to a batch, confirm its exact metric reproduces the known-correct example on record. (detail: memory "feedback_classification_bar_validate_before_scale")

## Git Worktree Location

Use the `worktree` skill at `~/.claude/skills/worktree/SKILL.md` for task isolation and new agent-created checkouts at `<primary-repository>/.worktrees/<agent>-<8-hex>/`. Existing Treehouse leases retain their legacy return procedure.

Reuse explicit user-selected, host-managed, and preassigned task checkouts.
Do not nest worktrees or claim their leases.

## Tool Preferences

**Zellij.** Read the `zellij` skill for shared context and “show me”.
**Web search/research.** Kagi (`mcp__kagi__kagi_search_fetch`, `mcp__kagi__kagi_extract`); WebSearch/WebFetch are blocked by GCP org policy. Codex (`mcp__codex__codex`) is the fallback for multi-step research Kagi can't cover. Only `gspace`/Drive tools reach internal documents. (`tool-operation`; detail: memory "reference_websearch_org_policy_blocked", "feedback_internal_doc_search_tool_capability")
**Google Workspace (gspace).** Use the `gspace` CLI via Bash, never `mcp__gspace__*` MCP tool functions — MCP coverage can gap silently (confirmed for Gmail: no `gmail_*` MCP functions despite valid `gmail.modify` scope) with no error signal, so an incomplete MCP tool list is not itself proof an operation is unavailable. (detail: memory "reference_gspace_cli_over_mcp")
**Bug reports.** Before filing a bug report or making a substantive revision, invoke `bug-reporter` as a separate subagent with the destination, supported markup, required fields, observed failure, and supplied evidence. Follow `~/.files/docs/bug-reports.md`; encourage load bearing screenshots and diagrams, and omit redundant prose or visuals. The reporter only drafts: no investigation, reproduction, fixes, submission, or nested writer/reviewer delegation. Resolve blockers, use its draft, then submit through the existing authorized workflow and verify the saved report, links, and images. Missing reproduction alone is not a blocker. Reuse an unchanged approved draft. If named selection is unavailable, use a generic drafting-only agent with the shared `~/.files/ai/agents/bug-reporter.md` definition; report a delegation gap if unavailable. Feature requests keep their existing workflows.
**1Password.** Use `mcp__1password__*` tools, never the `op` CLI; missing MCP coverage is a gap to flag, not a reason to fall back. (dual-account gotcha: `tool-operation`; detail: memory "reference_1password_dual_account_op_lookup")
**Sandbox retries.** Before every `dangerouslyDisableSandbox: true` retry, name the restriction that failed and mention `/sandbox` manages restrictions. (detail: memory "feedback_sandbox_command_mention_omitted")

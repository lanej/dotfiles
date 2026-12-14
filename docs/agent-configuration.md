# Maintaining dotfiles agent configuration

Dotfiles owns the shared workstation instructions in `codex/` and `claude/`, skills in `ai/skills/`, agents in `ai/agents/`, and commands in `claude/commands/`. Keep organization-specific guidance in its owning organization or project configuration.

New entries under `ai/{agents,skills}/` and `claude/commands/` are ignored by default so local experiments stay local. Deliberately version a repository-owned entry with `git add -f PATH`; tracked files remain tracked. Anthropic-published skills remain external; see [the external skill policy](../ai/skills/ANTHROPIC-SKILLS.md).

Read [the skill-maintenance policy](skill-maintenance.md) before changing instruction sources. Run the affected checks and review the staged diff before committing. Use [the setup requirements](setup-requirements.md) and [the configuration guide](configuration.md) when changing configuration or installation.

## Workstation installation

`make claude-config` links Claude settings, global instructions, and top-level commands and workflows into real directories under `~/.claude/`. `make claude-shared` refreshes shared skills and agents. Existing links point to their source files, so edits are live in the owning checkout; rerun the relevant target to discover new entries or retire broken managed links. These operations apply workstation configuration and are separate from installing project engineering guidance.

The `.claude/settings.json` source is tracked. The `claude-settings` Git clean filter configured by `make claude-config` removes bookkeeping keys such as `feedbackSurveyState`. Preserve unrelated local entries. Codex MCP configuration is manually curated; do not import or re-enable servers as a side effect.

`make codex-config` enables structured questions in Default mode when the installed Codex CLI advertises the `default_mode_request_user_input` feature. This feature is under development. To opt out across setup runs, set `default_mode_request_user_input = false` under `[features]` in `~/.codex/config.toml` or `$CODEX_HOME/config.toml` if configured. Setup preserves explicit values. Start a fresh Codex session to load the setting.

## Dotfiles as a source-code project

`source-code.toml` declares this repository’s beta, owned tool profile with new-surface adoption. `AGENTS.override.md` routes to the authored repository instructions and the installed `.agents/source-code.md` policy. Codex reads `.agents/skills/`; Claude uses repository-local `.claude/skills/` links to those same packages. These project instructions are distinct from the workstation sources this repository distributes.

From this checkout, preview and refresh the installed profile with:

```sh
source-code setup --repo . --authority owned --adoption new --conflict skip --dry-run
source-code setup --repo . --authority owned --adoption new --conflict skip
source-code validate --repo . --strict
```

Review the preview before applying it. Dotfiles uses the installed policy for guidance and runs its existing component checks independently. See the [Source Code integration guide](repository-bootstrap.md) for checkout setup and linked-project migration.

Commit the managed profile, installed packages, and `.agents/repo-bootstrap.json` together. Keep unrelated local agent state untracked. Start a new agent session or reload skill discovery after installing or refreshing the profile.

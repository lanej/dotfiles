#!/bin/bash

# This function prompts the user for a query and provides the copilot command stdin as context
ask_copilot() {
	prompt="$1"
	command=${2:-"explain"}
	input="$(cat)"
	gh copilot "$command" "$prompt:\n$input"
}

create_task() {
	llm -m llama3.1:8b "Create a Phabricator Task Title, Summary, Description and Acceptance Criteria: $*" | dotfiles-view --language markdown --paging=never
}

alias dcp='claude --dangerously-skip-permissions'
alias dc="claude --permission-mode bypassPermissions --settings '{\"crossSessionInbound\":\"accept\"}'"

claude-vertex() {
	export ANTHROPIC_VERTEX_PROJECT_ID=easypost-platform
	export CLAUDE_CODE_USE_VERTEX=1
	export CLAUDE_CODE_USE_BEDROCK=""
	echo "🏢 Claude Code → EasyPost Vertex AI (easypost-platform)"
	echo "   Privacy: MEDIUM (metadata visible to EasyPost admins)"
	echo "   Run 'claude-check' to verify logging status"
}

claude-bedrock() {
	# Reuse the same long-lived key as Codex, loaded by zsh/zshrc.
	if [ -z "$AWS_BEARER_TOKEN_BEDROCK" ]; then
		echo "claude-bedrock: AWS_BEARER_TOKEN_BEDROCK not set - open a new shell or run: source ~/.config/bedrock/env" >&2
		return 1
	fi

	echo "🟠 Claude Code → AWS Bedrock (long-lived key, no SSO)"

	AWS_REGION="${AWS_REGION:-us-west-2}" \
		claude --settings '{"env":{"CLAUDE_CODE_USE_BEDROCK":"1","CLAUDE_CODE_USE_VERTEX":"","ANTHROPIC_VERTEX_PROJECT_ID":"","ANTHROPIC_DEFAULT_SONNET_MODEL":"us.anthropic.claude-sonnet-5-5","ANTHROPIC_DEFAULT_HAIKU_MODEL":"us.anthropic.claude-haiku-5-5"}}' "$@"
}
cbd() {
	if [ "$#" -gt 0 ]; then
		echo "cbd: no arguments allowed (use claude-bedrock directly for custom flags)" >&2
		return 1
	fi
	claude-bedrock --dangerously-skip-permissions
}

codex() {
	"$HOME/.files/bin/codex-wrapper" "$@"
}

claude() {
	"$HOME/.files/bin/claude-wrapper" "$@"
}

codex-bedrock() {
	# No SSO, no per-run token generation: the long-lived Bedrock API key in
	# ~/.config/bedrock/env is already sourced into every shell (zsh/zshrc)
	# and is what codex/bedrock.config.toml's native amazon-bedrock provider
	# reads via AWS_BEARER_TOKEN_BEDROCK. This is just a thin, explicit entry
	# point onto that already-ambient credential - not a credential fetcher.
	if [ -z "$AWS_BEARER_TOKEN_BEDROCK" ]; then
		echo "codex-bedrock: AWS_BEARER_TOKEN_BEDROCK not set - open a new shell or run: source ~/.config/bedrock/env" >&2
		return 1
	fi

	echo "🟠 Codex CLI → AWS Bedrock (long-lived key, no SSO)"

	codex --profile bedrock "$@"
}

codex-bedrock-direct() {
	if [ -z "${AWS_BEARER_TOKEN_BEDROCK:-}" ]; then
		echo "codex-bedrock-direct: AWS_BEARER_TOKEN_BEDROCK not set - source ~/.config/bedrock/env" >&2
		return 1
	fi

	echo "🟠 Codex CLI → AWS Bedrock directly (us-east-1, router bypassed)" >&2
	codex \
		-c 'model_provider="amazon-bedrock"' \
		-c 'model="openai.gpt-6.1-sol"' \
		-c 'model_reasoning_summary="none"' \
		-c 'model_providers.amazon-bedrock.base_url="https://bedrock-mantle.us-east-1.api.aws/openai/v1"' \
		-c 'model_providers.amazon-bedrock.aws.region="us-east-1"' \
		"$@"
}
alias cxd='codex-bedrock-direct'

claude-status() {
	local project="${ANTHROPIC_VERTEX_PROJECT_ID:-easypost-platform}"
	echo "Current project: $project"
	if [ "$project" = "easypost-platform" ]; then
		echo "Context: 🏢 Work (shared EasyPost infrastructure)"
	elif [ "$project" = "joshlane-claude-private" ]; then
		echo "Context: 🔒 Personal (private infrastructure)"
	else
		echo "Context: ⚠️  Unknown project"
	fi
}

dcc() {
				claude --dangerously-skip-permissions --continue --permission-mode bypassPermissions --settings '{"crossSessionInbound":"accept"}' || dc
}

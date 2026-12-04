.DEFAULT_GOAL := sync
DOTFILES := $(CURDIR)
MAKE_SCRIPTS := $(dir $(abspath $(firstword $(MAKEFILE_LIST))))scripts/make
# Bootstrap installs its managed runtime here even before shell setup exists.
export PATH := $(HOME)/.local/bin:$(PATH)
GO ?= go
INSTRUCTION_SIZE_BASE ?= HEAD
UNAME_S := $(shell uname -s)
include $(MAKE_SCRIPTS)/../../config/targets.mk
# Share one validated TOML resolver with bootstrap. Resolve only when a target
# consumes settings, so basic linking remains usable before Python is installed.
ifneq ($(origin DOTFILES_CONFIG),undefined)
export DOTFILES_CONFIG
endif
ifneq ($(origin IS_EASYPOST),undefined)
$(error IS_EASYPOST is retired; select configuration sets in ~/.config/dotfiles/config.toml)
endif
shell-quote = '$(subst ','"'"',$(1))'
DOTFILES_CONFIG_ARG = $(if $(filter undefined,$(origin DOTFILES_CONFIG)),,--config $(call shell-quote,$(DOTFILES_CONFIG)))
# Make's shell expressions use the incoming PATH rather than the recipe export.
DOTFILES_PYTHON = $(or $(wildcard $(HOME)/.local/bin/python3),python3)
# Cache validated settings after the first consumer requests them.
define resolve-dotfiles-config
$(eval DOTFILES_RESOLVED := $(shell $(call shell-quote,$(DOTFILES_PYTHON)) "$(MAKE_SCRIPTS)/../dotfiles-config.py" $(DOTFILES_CONFIG_ARG) --platform "$(UNAME_S)" --format make))
$(if $(strip $(DOTFILES_RESOLVED)),,$(error Invalid dotfiles configuration; see diagnostic above))
$(foreach setting,$(DOTFILES_RESOLVED),$(eval override $(setting)))
$(eval resolve-dotfiles-config :=)
endef
config-value = $(strip $(resolve-dotfiles-config)$($(1)))
comma := ,
SETUP_TARGETS = $(subst $(comma), ,$(call config-value,DOTFILES_SETUP_TARGETS))
NATIVE_SET = $(or $(DOTFILES_NATIVE_SET_$(UNAME_S)),$(error Unsupported OS $(UNAME_S)))
BASE_TARGETS = $(DOTFILES_NATIVE_TARGETS_$(UNAME_S))

# The runner reports every step and returns failure only after trying them all.
all setup: configure

.PHONY: bootstrap install
bootstrap install:
	@bash "$(DOTFILES)/bootstrap.sh" "$@"

.PHONY: config-init config plan test-dotfiles-config test-dotfiles-config-editor
config-init:
	@bash "$(MAKE_SCRIPTS)/init-config.sh" "$(HOME)" "$(NATIVE_SET)"

config:
	@python3 "$(MAKE_SCRIPTS)/../dotfiles-config.py" $(DOTFILES_CONFIG_ARG) --platform "$(UNAME_S)"

plan:
	@python3 "$(MAKE_SCRIPTS)/../dotfiles-config.py" $(DOTFILES_CONFIG_ARG) --platform "$(UNAME_S)" --format plan

test-dotfiles-config:
	@python3 "$(DOTFILES)/scripts/test-dotfiles-config.py"

.PHONY: source-code-python-tools source-code-python-check test-python-quality
source-code-python-tools:
	@python3 "$(DOTFILES)/scripts/check-python.py" tools

source-code-python-check:
	@python3 "$(DOTFILES)/scripts/check-python.py" all

test-python-quality:
	@python3 "$(DOTFILES)/scripts/test-python-quality.py"

.PHONY: test-source-code-hydration
test-source-code-hydration:
	@python3 "$(DOTFILES)/scripts/test-source-code-hydration.py"

.PHONY: test-repo-bootstrap
test-repo-bootstrap:
	@python3 "$(DOTFILES)/scripts/test-repo-bootstrap.py"

source-code-config:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"

.PHONY: test-go-quality
test-go-quality:
	@python3 "$(DOTFILES)/scripts/test-go-quality.py"

test-dotfiles-config-editor:
	$(call require-command,nvim)
	$(call require-command,taplo)
	@nvim --headless -u NONE -i NONE -n -l "$(DOTFILES)/nvim/tests/dotfiles-config-schema.lua"

base: config-init
base: SELECTED_TARGETS = $(BASE_TARGETS)
configure: SELECTED_TARGETS = $(SETUP_TARGETS)
configure: export DOTFILES_WORKTREE_POLICY_ENABLED = $(if $(filter worktree-policy,$(subst $(comma), ,$(call config-value,DOTFILES_TOOLS))),true,false)
configure: export DOTFILES_WORKTREE_MANAGER_ENABLED = $(if $(filter worktree-manager,$(subst $(comma), ,$(call config-value,DOTFILES_TOOLS))),true,false)
base configure:
ifneq ($(findstring n,$(firstword $(filter-out --%,$(MAKEFLAGS)))),)
	+@$(MAKE) -f "$(firstword $(MAKEFILE_LIST))" --no-print-directory --keep-going $(or $(SELECTED_TARGETS),setup-empty)
else
	+@bash "$(DOTFILES)/scripts/setup-checklist.sh" $(MAKE) -f "$(firstword $(MAKEFILE_LIST))" --no-print-directory --keep-going -- $(SELECTED_TARGETS)
endif

setup-empty:
	@echo "No configuration targets selected. See make config."

define require-command
	@bash "$(MAKE_SCRIPTS)/require.sh" command "$(1)"
endef

define require-os
	@bash "$(MAKE_SCRIPTS)/require.sh" os "$(1)" "$(UNAME_S)" "$@"
endef

instruction-size:
	$(call require-command,git)
	$(call require-command,jq)
	@bash "$(DOTFILES)/claude/evals/skill-maintenance/check_size.sh" --base "$(INSTRUCTION_SIZE_BASE)" --installed-home "$(HOME)"

lint: shellcheck shell-format-check audit-skills instruction-size theme-check lua-check

.PHONY: lua-check lua-format
lua-check:
	$(call require-command,stylua)
	$(call require-command,luacheck)
	@python3 "$(DOTFILES)/scripts/lua-quality.py"
lua-format:
	$(call require-command,stylua)
	$(call require-command,luacheck)
	@python3 "$(DOTFILES)/scripts/lua-quality.py" --fix

.PHONY: theme-generate theme-check theme-cache theme-audit test-theme test-theme-native test-theme-presentation
THEME_REVIEW_DIR ?= $(DOTFILES)/.theme-syntax-review
THEME_TREESITTER_SITE ?=
THEME_STUDIO_ROOT ?=
THEME_CODEX_CAPTURE_BIN ?=
THEME_CHARMED_BIN ?=
THEME_CHARMED_ROOT ?=
theme-generate:
	@python3 "$(DOTFILES)/scripts/theme.py"
theme-check:
	@python3 "$(DOTFILES)/scripts/theme.py" --check
theme-cache:
	$(call require-command,bat)
	@bat cache --build
.PHONY: lumis-queries
lumis-queries:
	@python3 "$(DOTFILES)/scripts/lumis-queries.py"
test-theme:
	@python3 "$(DOTFILES)/scripts/test-theme.py"
	@python3 "$(DOTFILES)/scripts/test-theme-review-contract.py"
	@python3 "$(DOTFILES)/scripts/test-theme-syntax-contract.py"
test-theme-presentation:
	@"$(UV)" run --script "$(DOTFILES)/scripts/test-theme-presentation.py"
test-theme-native:
	@"$(UV)" run --script "$(DOTFILES)/scripts/test-theme-native.py"
theme-audit:
	@"$(UV)" run --script "$(DOTFILES)/scripts/test-theme-native.py" --profile syntax --review-dir "$(THEME_REVIEW_DIR)" $(if $(THEME_TREESITTER_SITE),--treesitter-site "$(THEME_TREESITTER_SITE)") $(if $(THEME_STUDIO_ROOT),--studio-root "$(THEME_STUDIO_ROOT)") $(if $(THEME_CODEX_CAPTURE_BIN),--codex-capture-bin "$(THEME_CODEX_CAPTURE_BIN)") $(if $(THEME_CHARMED_BIN),--charmed-bin "$(THEME_CHARMED_BIN)") $(if $(THEME_CHARMED_ROOT),--charmed-root "$(THEME_CHARMED_ROOT)")

.PHONY: shell-format shell-format-check
shell-format:
	@bash "$(MAKE_SCRIPTS)/shell-format.sh" "$(DOTFILES)" --write
shell-format-check:
	@bash "$(MAKE_SCRIPTS)/shell-format.sh" "$(DOTFILES)" --check

shellcheck:
	$(call require-command,shellcheck)
	@bash "$(MAKE_SCRIPTS)/shellcheck.sh" "$(DOTFILES)"

mermaid-config:
	@python3 "$(DOTFILES)/scripts/mermaid-cli.py" "$(DOTFILES)"

.PHONY: test-mermaid-cli
test-mermaid-cli:
	@python3 "$(DOTFILES)/scripts/test-mermaid-cli.py"

treehouse-config:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"


.PHONY: pi-config
pi-config: pi-resources
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"





.PHONY: test-paseo-tasks test-paseo-task-import test-paseo-task-router test-paseo-tasks-ui paseo-tasks-config
test-paseo-tasks:
	@npm --prefix "$(DOTFILES)/paseo-tasks" test

test-paseo-task-import:
	@node "$(DOTFILES)/scripts/test-paseo-task-import.mjs"

test-paseo-task-router:
	@node "$(DOTFILES)/scripts/test-paseo-task-router.mjs"

test-paseo-tasks-ui:
	@node "$(DOTFILES)/scripts/test-paseo-tasks-ui.mjs"

paseo-tasks-config:
	@node "$(DOTFILES)/scripts/paseo-tasks-config.mjs" "$(HOME)/.pi/agent/settings.json" "$(HOME)/.pi/agent/models.json"

banner:
	@cat banner.txt
dev:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
shell:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
zsh: zsh-config zsh-plugins
.PHONY: zsh-completions test-zsh-completions
zsh-completions:
	@bash "$(MAKE_SCRIPTS)/completions.sh" "$(HOME)"
test-zsh-completions:
	@python3 "$(DOTFILES)/scripts/test-zsh-completions.py"
zsh-config: shell
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
zsh-plugins: zsh-config
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
tmux: tmux-config tmux-plugins
tmux-config:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
tmux-plugins: tmux-config
	$(call require-command,tmux)
	$(call require-command,git)
	@bash "$(DOTFILES)/scripts/install-tmux-plugins.sh" "$(DOTFILES)"
tmux-status-legend:
	@"$(DOTFILES)/bin/tmux-claude-state" legend
tmux-program-status:
	@"$(if $(AGENT_STATUS_SOURCE),$(AGENT_STATUS_SOURCE),$(HOME)/src/agent-status-broker)/tmux/build" "$(HOME)/.local/bin/tmux-program-status"
zellij: zellij-config
.PHONY: zellij-runtime
zellij-runtime:
	@bash "$(MAKE_SCRIPTS)/bootstrap-task.sh" "$@" "$(DOTFILES)"
.PHONY: zellij-copy-hop test-zellij-copy-hop
zellij-copy-hop:
	@python3 "$(DOTFILES)/scripts/install-zellij-copy-hop.py"
test-zellij-copy-hop:
	@cargo fmt --manifest-path "$(DOTFILES)/zellij/copy-hop/Cargo.toml" --check
	@cargo clippy --locked --all-targets --manifest-path "$(DOTFILES)/zellij/copy-hop/Cargo.toml" -- -D warnings
	@$(UV) run --script "$(DOTFILES)/scripts/test-zellij-copy-hop.py"
.PHONY: zellij-command-prompt test-zellij-command-prompt test-zellij-session-keys
zellij-command-prompt:
	@python3 "$(DOTFILES)/scripts/install-zellij-command-prompt.py"
test-zellij-command-prompt: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-command-prompt.py"
test-zellij-session-keys: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-command-prompt.py" --session-keys
.PHONY: zellij-status zellij-helpers test-zellij-helpers test-zellij-pane test-zellij-status
zellij-helpers:
	@bash "$(DOTFILES)/scripts/build-zellij-helpers.sh"
test-zellij-helpers: zellij-helpers
	@cargo fmt --all --manifest-path "$(DOTFILES)/zellij/Cargo.toml" --check
	@cargo clippy --locked --all-targets --manifest-path "$(DOTFILES)/zellij/Cargo.toml" -- -D warnings
	@cargo test --locked --manifest-path "$(DOTFILES)/zellij/Cargo.toml"
	@python3 "$(DOTFILES)/scripts/test-zellij-status-config.py"
	@python3 "$(DOTFILES)/scripts/test-zellij-helpers.py"
test-zellij-pane: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-helpers.py" --live-panes
.PHONY: test-zellij-file-hints
test-zellij-file-hints: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-file-hints.py"
.PHONY: test-zellij-notifications test-zellij-notifications-ui
test-zellij-notifications: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-notifications.py"
test-zellij-notifications-ui: zellij-helpers
	@$(UV) run --script "$(DOTFILES)/scripts/test-zellij-notifications-ui.py"
zellij-status: zellij-helpers
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)" "$(ZELLIJ_STATUS_WASM)"
zellij-config:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)" "$(ZELLIJ_STATUS_WASM)"
sql-formatters:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
vim: vim-config sql-formatters
vim-config: nvim-gh-review
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
.PHONY: nvim-gh-review
nvim-gh-review:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
X:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
ruby:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
git:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
mergiraf-config:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
gpg:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
yabai:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
polybar:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
bspwm:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
kitty: kitty-config kitty-terminfo
kitty-config:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
python:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
wezterm:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
# Opt-in restore: quit Amphetamine first; its preferences must not be symlinked.
AMPHETAMINE_PREFS ?= $(HOME)/Library/Containers/com.if.Amphetamine/Data/Library/Preferences/com.if.Amphetamine
amphetamine:
	@bash "$(MAKE_SCRIPTS)/amphetamine.sh" "$(DOTFILES)" "$(AMPHETAMINE_PREFS)" "$(UNAME_S)"
MENUBAR_STATS_PREFS ?= $(HOME)/Library/Group Containers/3EYN7PPTPF.com.fabriceleyne.menubarstats/Library/Preferences/3EYN7PPTPF.com.fabriceleyne.menubarstats
menubar-stats:
	@bash "$(MAKE_SCRIPTS)/menubar-stats.sh" "$(DOTFILES)" "$(MENUBAR_STATS_PREFS)" "$(UNAME_S)"
undercurl:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
go:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
cargo:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
dev-cache-config:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
FORCE:
DEV_CACHE_NODE_PATH ?=
DEV_CACHE_PYTHON ?=
DEV_CACHE_GO_PATH ?=
DEV_CACHE_GOPATH ?=
dev-cache-schedule: dev-cache-config FORCE
	@bash "$(MAKE_SCRIPTS)/schedule-maintenance.sh" dev-cache "$(DOTFILES)" "$(HOME)" "$(UNAME_S)" "$(DEV_CACHE_NODE_PATH)" "$(DEV_CACHE_GOPATH)" "$(DEV_CACHE_PYTHON)" "$(DEV_CACHE_GO_PATH)"

.PHONY: dev-cache-clean dev-cache-clean-preview
DEV_CACHE_BUDGETS = $(or $(wildcard $(HOME)/.config/dev-cache-budgets.json),$(DOTFILES)/rc/dev-cache-budgets.json)
dev-cache-clean:
	@$(call shell-quote,$(DOTFILES_PYTHON)) "$(DOTFILES)/bin/dev-cache-prune" --artifacts-only --config "$(DEV_CACHE_BUDGETS)"

dev-cache-clean-preview:
	@$(call shell-quote,$(DOTFILES_PYTHON)) "$(DOTFILES)/bin/dev-cache-prune" --artifacts-only --config "$(DEV_CACHE_BUDGETS)" --dry-run

test-dev-cache-prune: FORCE
	@python3 "$(DOTFILES)/scripts/test-dev-cache-prune.py"
test-tmp-cleanup: FORCE
	@python3 "$(DOTFILES)/scripts/test-tmp-cleanup.py"
test-git-worktree-cleanup: FORCE
	@python3 "$(DOTFILES)/scripts/test-git-worktree-cleanup.py"
	@python3 "$(DOTFILES)/scripts/test-git-worktree-size-cache.py"
	@python3 "$(DOTFILES)/scripts/test-git-worktree-wip-push.py"
.PHONY: worktree-policy-native test-git-worktree-policy test-treehouse-worktree-policy test-install-git-worktree-hooks
worktree-policy-native:
	@sh "$(DOTFILES)/scripts/build-worktree-policy.sh" "$(DOTFILES)/tools/worktree-policy/target"

test-git-worktree-policy: worktree-policy-native
	@GIT_WORKTREE_POLICY_BINARY="$(DOTFILES)/tools/worktree-policy/target/git-worktree-policy" "$(UV)" run --no-project "$(DOTFILES)/scripts/test-git-worktree-policy.py"
test-treehouse-worktree-policy: worktree-policy-native
	@GIT_WORKTREE_POLICY_BINARY="$(DOTFILES)/tools/worktree-policy/target/git-worktree-policy" "$(UV)" run --no-project "$(DOTFILES)/scripts/test-treehouse-worktree-policy.py" --git "$(GIT_WORKTREE_HOOKS_GIT)"
.PHONY: test-worktree-manager
test-worktree-manager:
	@"$(UV)" run --no-project "$(DOTFILES)/scripts/test-worktree-manager.py" --binary "$(WORKTREE_MANAGER_BINARY)" --git "$(GIT_WORKTREE_HOOKS_GIT)"
test-install-git-worktree-hooks:
	@"$(UV)" run --no-project --python ">=3.11" bash "$(DOTFILES)/scripts/test-install-git-worktree-hooks.sh" --archive "$(GIT_WORKTREE_HOOKS_ARCHIVE)"
claude-plugins:
	$(call require-command,claude)
	@"$(DOTFILES)/bin/claude-remove-blocked-plugins" --blocklist "$(DOTFILES)/claude/blocked-plugins.json"
software-standard:
	@python3 "$(DOTFILES)/scripts/install-software-standard.py" --source "$(DOTFILES)/ai/skills/builder" --home "$(HOME)" --project-only

claude-shared: software-standard
	@python3 "$(DOTFILES)/bin/sync-claude-shared" --source "$(DOTFILES)/ai" --home "$(HOME)"
claude-config claude-shared codex-skills agent-status-broker: paseo-agent-cleanup
.PHONY: paseo-agent-cleanup
paseo-agent-cleanup:
	@python3 "$(DOTFILES)/bin/sync-agent-status-hooks" --home "$(HOME)"
claude: claude-config claude-plugins agent-status-broker claude-shared
claude-config: software-standard
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
codex-skills: software-standard
	@python3 "$(DOTFILES)/bin/sync-codex-skills" --source "$(DOTFILES)/ai/skills" --home "$(HOME)"
agent-status-broker:
	@AGENT_STATUS_GO="$(GO)" "$(DOTFILES)/scripts/install-agent-status-broker" --no-start $(AGENT_STATUS_INSTALL_FLAGS)
# The aggregate waits for hook migration before installing Codex hooks. The
# standalone config target remains usable without the broker.
codex-tmux: agent-status-broker
# Both installers edit config.toml; sequence them even under parallel make.
codex-tmux codex-tmux-config: codex-permissions
	$(call require-command,$(UV))
	@"$(UV)" run --no-project --python '>=3.11' python "$(DOTFILES)/bin/sync-codex-tmux-hooks"
# The codex aggregate runs this after its other hook installers finish.
codex:
	$(call require-command,$(UV))
	@"$(UV)" run --script "$(DOTFILES)/bin/codex-worktree-config" --install

codex-worktree-hook:
	$(call require-command,$(UV))
	@"$(UV)" run --script "$(DOTFILES)/bin/codex-worktree-config" --install

test-codex-worktree-hook: FORCE
	$(call require-command,$(UV))
	@"$(UV)" run --no-project --python '>=3.11' python "$(DOTFILES)/scripts/test-codex-worktree-hook.py"
codex-agents:
	@python3 "$(DOTFILES)/bin/sync-codex-agents" --source "$(DOTFILES)/ai/agents" --home "$(HOME)"
codex-env:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
codex: claude codex-skills codex-agents codex-tmux codex-config
.PHONY: codex-permissions
# Full configuration installs the theme via codex-env. Include its selection in
# the same TOML write as the defaults, even when parallel targets share this step.
codex-theme-option = $(if $(filter codex codex-config,$(MAKECMDGOALS)),--theme sage-midnight)
codex-permissions:
	$(call require-command,$(UV))
	@"$(UV)" run --script "$(DOTFILES)/bin/sync-codex-permissions" --github-enabled "$(call config-value,DOTFILES_CODEX_GITHUB_ENABLED)" --easypost "$(call config-value,DOTFILES_CODEX_EASYPOST)" $(codex-theme-option)
.PHONY: codex-guidance
codex-config: codex-guidance codex-permissions
codex-guidance: codex-env codex-skills
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)" "$(call config-value,DOTFILES_CODEX_EASYPOST)"
# Retain a clear failure for old callers instead of silently restoring servers.
.PHONY: codex-mcp
codex-mcp:
	@"$(DOTFILES)/bin/sync-codex-mcp-servers"
quarto:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
gpg-restore:
	@bash "$(MAKE_SCRIPTS)/gpg-restore.sh"
presenterm:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
mail:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
test-pragmatic-hexagonal:
	@python3 "$(DOTFILES)/ai/skills/builder/scripts/check_examples.py"

test:
	@pytest bin/*_test.py

.PHONY: test-codex-cleanup
test-codex-cleanup:
	@"$(UV)" run --no-project --python '>=3.11' --with pytest python -m pytest -q bin/codex-cleanup_test.py

codex: codex-worktree-exit-hook
codex-worktree-exit-hook: codex-tmux
	@python3 "$(DOTFILES)/bin/codex-worktree-exit-hook" --install

.PHONY: test-codex-worktree-exit
test-codex-worktree-exit:
	@"$(UV)" run --script "$(DOTFILES)/scripts/test-codex-worktree-exit.py"

.PHONY: test-agent-worktree test-agent-treehouse
test-agent-worktree:
	@"$(UV)" run --script "$(DOTFILES)/scripts/test-agent-worktree.py"

test-agent-treehouse:
	@AGENT_WORKTREE_TEST_LEGACY=1 "$(UV)" run --script "$(DOTFILES)/scripts/test-agent-worktree.py"

audit-skills:
	@"$(DOTFILES)/bin/claude-skill-audit"

ui-review:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"
test-ui-review: test-ui-review-installer
	@python3 "$(DOTFILES)/scripts/test-viewrule.py"
.PHONY: test-ui-review-installer
test-ui-review-installer:
	@python3 "$(DOTFILES)/scripts/test-install-viewrule.py"

# Opt-in services stay out of SETUP_TARGETS.
# The helper remembers the selected server, falling back to dev on first setup.
ATUIN_SYNC_HOST ?=
UV ?= uv
atuin-sync:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/setup-atuin-sync.py" --host "$(ATUIN_SYNC_HOST)"

test-atuin-sync:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/test-atuin-sync.py"

.PHONY: test-install-entrypoint
test-install-entrypoint:
	@python3 "$(DOTFILES)/scripts/test-install-entrypoint.py"

test-bootstrap:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/test-bootstrap.py"

BEDROCK_TOKEN_FILE ?=
export BEDROCK_TOKEN_FILE
bedrock-credentials:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/setup-bedrock-credentials.py"

.PHONY: bedrock-router
bedrock-router:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/install-bedrock-router.py"

test-bootstrap-nvim:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/test-bootstrap-nvim.py"

kitty-terminfo:
	$(call require-command,tic)
	$(call require-command,infocmp)
	@bash "$(MAKE_SCRIPTS)/bootstrap-task.sh" "$@" "$(DOTFILES)"

test-kitty-ssh:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/test-kitty-ssh.py"

test-yabai-browser-focus:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/test-yabai-browser-focus.py"

.PHONY: kitty-native-hints
kitty-native-hints:
	@bash "$(DOTFILES)/scripts/build-kitty-native-hints.sh"

test-kitty-last-url:
	@kitty +runpy "import runpy; runpy.run_path('$(DOTFILES)/scripts/test-kitty-last-url.py', run_name='__main__')"

.PHONY: keybindings check-keybindings generate-keybindings test-keybindings
keybindings:
	@"$(UV)" run --no-project "$(DOTFILES)/scripts/keybindings.py" list

check-keybindings:
	@"$(UV)" run --no-project "$(DOTFILES)/scripts/keybindings.py" check

generate-keybindings:
	@"$(UV)" run --no-project "$(DOTFILES)/scripts/keybindings.py" generate

test-keybindings:
	@"$(UV)" run --no-project "$(DOTFILES)/scripts/test-keybindings.py"
	@"$(UV)" run --no-project "$(DOTFILES)/scripts/keybindings.py" check

.PHONY: test-kitty-tab-titles
test-kitty-tab-titles: zellij-helpers
	@kitty +runpy "import runpy; runpy.run_path('$(DOTFILES)/scripts/test-kitty-tab-titles.py', run_name='__main__')"

test-tmux-session-fallback:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/test-tmux-session-fallback.py"

atuin-server:
	@bash "$(MAKE_SCRIPTS)/atuin-server.sh" "$(DOTFILES)" "$(HOME)" "$(UNAME_S)"

atuin-tunnel:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/setup-atuin-sync.py" --host "$(ATUIN_SYNC_HOST)" --tunnel-only

claude-json-prune-schedule:
	@bash "$(MAKE_SCRIPTS)/schedule-maintenance.sh" claude-json "$(DOTFILES)" "$(HOME)" "$(UNAME_S)"

.PHONY: all base configure setup setup-empty lint shellcheck audit-skills instruction-size zsh tmux zellij vim kitty claude codex codex-tmux codex-env FORCE test test-ui-review test-setup test-zellij  test-zellij-layout test-zellij-sessions test-zsh-startup benchmark-zsh-startup amphetamine menubar-stats

test-setup:
	@python3 "$(DOTFILES)/scripts/test-setup.py"

.PHONY: test-zellij-attach
test-zellij-attach: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-attach.py"

.PHONY: test-zellij-move
test-zellij-move: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij.py" --move-pane

.PHONY: test-zellij-swap
test-zellij-swap: zellij-helpers
	@cargo test --locked --manifest-path "$(DOTFILES)/zellij/status/Cargo.toml" captured_nonleader_survives_election_but_rejects_stale_identity
	@python3 "$(DOTFILES)/scripts/test-zellij.py" --swap-tab

test-zellij: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij.py"
.PHONY: test-zellij-codex-titles
test-zellij-codex-titles: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-codex-titles.py"
.PHONY: test-zellij-claude-titles
test-zellij-claude-titles: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-claude-titles.py"
.PHONY: test-zellij-shell-titles
test-zellij-shell-titles: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-shell-titles-cleanup.py"
	@python3 "$(DOTFILES)/scripts/test-zellij-shell-titles.py"
.PHONY: test-zellij-navigation
test-zellij-navigation: zellij-helpers
	@python3 "$(DOTFILES)/scripts/sync-zellij-contract.py" --check
	@python3 "$(DOTFILES)/scripts/test-zellij-navigation.py"


test-zellij-layout: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-layout.py"

.PHONY: test-zellij-clipboard
test-zellij-clipboard: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-clipboard.py"

test-zellij-status: test-zellij-helpers
	@cargo test --locked --manifest-path "$(DOTFILES)/zellij/status/Cargo.toml"
	@"$(UV)" run --script "$(DOTFILES)/scripts/test-zellij-status.py"
.PHONY: test-zellij-auto-title
test-zellij-auto-title: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-auto-title.py"
.PHONY: test-zellij-tab-labels
test-zellij-tab-labels: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-zellij-tab-labels.py"

.PHONY: test-zellij-ancestor-navigation
test-zellij-ancestor-navigation:
	@python3 "$(DOTFILES)/scripts/test-zellij-sessions.py" --ancestor-navigation-only

.PHONY: test-zellij-session-cycles
test-zellij-session-cycles:
	@python3 "$(DOTFILES)/scripts/test-zellij-session-cycles.py"

test-zellij-sessions: zellij-helpers test-zellij-session-cycles
	@python3 "$(DOTFILES)/scripts/test-zellij-sessions.py"

.PHONY: directory-picker
directory-picker:
	@mkdir -p "$(HOME)/.local/libexec/dotfiles"
	@$(GO) -C "$(DOTFILES)/tools/directory-picker" build -mod=readonly -trimpath -o "$(HOME)/.local/libexec/dotfiles/directory-picker-ui" .

.PHONY: test-directory-picker
test-directory-picker:
	@python3 "$(DOTFILES)/scripts/test-directory-picker.py"

test-zsh-startup:
	@python3 "$(DOTFILES)/scripts/test-zsh-startup.py"

ZSH_BENCHMARK_ARGS ?=
benchmark-zsh-startup:
	@python3 "$(DOTFILES)/scripts/benchmark-zsh-startup.py" $(ZSH_BENCHMARK_ARGS)

ac-awake-status:
	@"$(DOTFILES)/bin/ac-awake-service" status
ac-awake-install:
	@sudo "$(DOTFILES)/bin/ac-awake-service" install
ac-awake-stop:
	@sudo "$(DOTFILES)/bin/ac-awake-service" stop
ac-awake-uninstall:
	@sudo "$(DOTFILES)/bin/ac-awake-service" uninstall
.PHONY: ac-awake-status ac-awake-install ac-awake-stop ac-awake-uninstall

# Control the installed Paseo LaunchAgents; stopping persists across logins.
PASEO_LAUNCH_AGENTS := local.paseo.relay local.paseo.daemon local.paseo.lan-ingress
paseo-start:
	$(call require-os,Darwin)
	@bash "$(MAKE_SCRIPTS)/paseo-lifecycle.sh" start "$(HOME)" $(PASEO_LAUNCH_AGENTS)

# Start the existing host and print its live pairing offer for another device.
paseo-pair:
	$(call require-os,Darwin)
	$(call require-command,paseo)
	$(call require-command,jq)
	@$(MAKE) --no-print-directory paseo-start
	@bash "$(MAKE_SCRIPTS)/paseo-lifecycle.sh" pair "$(HOME)"

paseo-stop:
	$(call require-os,Darwin)
	@bash "$(MAKE_SCRIPTS)/paseo-lifecycle.sh" stop "$(HOME)" $(PASEO_LAUNCH_AGENTS)

test-paseo-lifecycle:
	@python3 "$(DOTFILES)/scripts/test-paseo-lifecycle.py"

.PHONY: paseo-start paseo-pair paseo-stop test-paseo-lifecycle

.PHONY: test-pragmatic-hexagonal

.PHONY: ep-direnv ep-direnv-uninstall
ep-direnv:
	@sh "$(DOTFILES)/scripts/install-ep-direnv.sh" install "$(DOTFILES)" "$(HOME)"
ep-direnv-uninstall:
	@sh "$(DOTFILES)/scripts/install-ep-direnv.sh" uninstall "$(DOTFILES)" "$(HOME)"

.PHONY: epenv
epenv: ep-direnv
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"

.PHONY: test-ssh-agent
test-ssh-agent: zellij-helpers
	@python3 "$(DOTFILES)/scripts/test-ssh-agent.py"

# Pi shares the existing skill catalog without a second copy.
.PHONY: pi pi-resources test-pi-resources
pi: pi-resources
pi-resources: codex-skills
	@python3 "$(DOTFILES)/bin/sync-pi-resources" --source "$(DOTFILES)/ai" --home "$(HOME)"
test-pi-resources:
	@python3 "$(DOTFILES)/scripts/test-pi-resources.py"

.PHONY: test-pi-components
test-pi-components:
	@bun run --cwd "$(DOTFILES)/tools/pi-components" check

firstmate-retire:
	@bash "$(MAKE_SCRIPTS)/config.sh" "$@" "$(DOTFILES)" "$(HOME)" "$(UV)" "$(UNAME_S)"

.PHONY: codex-octo-hook test-codex-octo-hook
codex-octo-hook:
	@python3 "$(DOTFILES)/bin/codex-octo-submit" --install

test-codex-octo-hook: FORCE
	@python3 "$(DOTFILES)/scripts/test-codex-octo-hook.py"

# Studio's project owns its versioned bundle and Pi resource configuration.
.PHONY: studio-install
studio-install:
	@HOME="$(HOME)" python3 "$(DOTFILES)/scripts/install-studio.py"

.PHONY: test-octo-manager-install
test-octo-manager-install:
	@python3 "$(DOTFILES)/scripts/test-octo-manager-install.py"

.PHONY: octo-manager-install octo-manager-reinstall octo-manager-pull-latest octo-manager-pull octo-manager-start octo-manager-restart
octo-manager-install octo-manager-reinstall octo-manager-pull-latest octo-manager-start octo-manager-restart:
	@python3 "$(DOTFILES)/scripts/install-octo-manager.py" "$(patsubst octo-manager-%,%,$@)" --home "$(HOME)"

octo-manager-pull: octo-manager-pull-latest

# SSH transport activation awaits the stable-socket production integration.
.PHONY: intent-install keylease-install intent-ssh intent-ssh-remove keylease-ssh-remove test-intent-ssh
intent-install keylease-install:
	@"$(UV)" run --no-project --python ">=3.11" python "$(DOTFILES)/scripts/install-approval-cli.py" "$(patsubst %-install,%,$@)"
intent-ssh:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/setup-intent-ssh.py"
keylease-ssh-remove: intent-ssh-remove
intent-ssh-remove:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/setup-intent-ssh.py" --remove
test-intent-ssh:
	@"$(UV)" run --no-project python "$(DOTFILES)/scripts/test-intent-ssh.py"

.PHONY: sync update-zellij update-projects project-updates test-project-update
sync: install

project-updates: update-projects

update-zellij:
	@bash "$(MAKE_SCRIPTS)/project-update.sh" "$(DOTFILES)" zellij

sync update-projects:
	@bash "$(MAKE_SCRIPTS)/project-update.sh" "$(DOTFILES)" --all

test-project-update:
	@"$(UV)" run --no-project --python ">=3.11" python "$(DOTFILES)/scripts/test-project-update.py"

.PHONY: test-nvim-beads test-nvim-beads-presentation test-nvim-beads-native check-beads-lua
test-nvim-beads:
	@python3 "$(DOTFILES)/scripts/test-nvim-beads.py"
test-nvim-beads-presentation:
	@python3 "$(DOTFILES)/scripts/test-nvim-beads.py" --presentation
check-beads-lua:
	@npm --prefix "$(DOTFILES)/tools/task-runtime" run check:beads-lua
test-nvim-beads-native:
	@env BEADS_TEST_BD="$(BEADS_TEST_BD)" BEADS_TEST_DOLT="$(BEADS_TEST_DOLT)" STUDIO_TEST_SOURCE="$(STUDIO_TEST_SOURCE)" bun "$(DOTFILES)/scripts/test-nvim-beads-native.mts"

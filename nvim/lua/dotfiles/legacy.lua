return function()
	-- TODO: ale is only used for legacy ruby linting but conform.nvim could replace this i think
	vim.g.ale_fixers = {
		ruby = { "rubocop" },
		rspec = { "rubocop" },
		["javascript.jsx"] = { "eslint" },
		javascript = { "eslint" },
		json = { "jq" },
		sh = { "shfmt" },
	}

	vim.g.ale_linters = {
		ruby = { "rubocop" },
		rspec = { "rubocop" },
		["javascript.jsx"] = { "eslint" },
		javascript = { "eslint" },
	}

	vim.g.ale_keep_list_window_open = 0
	vim.g.ale_lint_delay = 200
	vim.g.ale_lint_on_enter = 1
	vim.g.ale_lint_on_save = 1
	vim.g.ale_lint_on_text_changed = "always"
	vim.g.ale_open_list = 0
	vim.g.ale_ruby_bundler_executable = "bundle"
	vim.g.ale_ruby_rubocop_executable = "bundle"
	vim.g.ale_set_loclist = 0
	vim.g.ale_linters_explicit = 1
	vim.g.ale_set_quickfix = 0
	vim.g.ale_sign_column_always = 1
	vim.g.ale_sign_error = ">>"
	vim.g.ale_echo_cursor = 0
	vim.g.ale_sign_offset = 1000000
	vim.g.ale_sign_warning = "--"
	vim.g.ale_completion_enabled = 0
	vim.g.ale_use_neovim_diagnostics_api = 1

	-- Clang format style options
	vim.g.clang_format_style_options = {
		AccessModifierOffset = -4,
		AllowShortIfStatementsOnASingleLine = "true",
		AlwaysBreakTemplateDeclarations = "true",
		Standard = "C++11",
	}

	-- Disable Jedi auto initialization
	vim.g.jedi_auto_initialization = 0
end

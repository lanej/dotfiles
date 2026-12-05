-- Render actual buffer cells so both the native Vim syntax and command-position
-- highlights must compose correctly. This file is run by scripts/test-theme.py.
local mode = vim.env.THEME_SHELL_MODE
if mode == "missing-shfmt" then
	vim.env.PATH = vim.fn.tempname()
	assert(vim.fn.executable("shfmt") == 0)
elseif mode == "treesitter" then
	vim.opt.runtimepath:prepend(assert(vim.env.THEME_TREESITTER_SITE))
end
vim.cmd("colorscheme dotfiles")
vim.g.markdown_fenced_languages = require("markdown-fenced-languages")
vim.cmd("syntax on")
vim.cmd("set nowrap nospell nocursorline nocursorcolumn conceallevel=0")
local roles = vim.json.decode(table.concat(vim.fn.readfile(vim.env.DOTFILES_THEME_DIR .. "/colors.json"))).roles
local normal = vim.api.nvim_get_hl(0, { name = "Normal", link = false }).fg
local function settle()
	local buf = vim.api.nvim_get_current_buf()
	assert(
		vim.wait(4000, function()
			return vim.b[buf].dotfiles_shell_commands_ready == vim.api.nvim_buf_get_changedtick(buf)
		end),
		"Command-position highlights did not settle for " .. vim.api.nvim_buf_get_name(buf)
	)
	vim.api.nvim__inspect_cell(1, 0, 0)
	vim.cmd("redraw!")
end

local function check_token(row, token, role)
	local line = vim.api.nvim_buf_get_lines(0, row - 1, row, false)[1]
	local column = assert(line:find(token, 1, true), line)
	vim.api.nvim_win_set_cursor(0, { row, column - 1 })
	vim.cmd("redraw!")
	local expected = tonumber(assert(roles[role:gsub("^!", "")]):sub(2), 16)
	for i = 1, #token do
		local pos = vim.fn.screenpos(0, row, column + i - 1)
		assert(pos.row > 0 and pos.col > 0, "Token outside the visible grid: " .. token)
		local cell = vim.api.nvim__inspect_cell(1, pos.row - 1, pos.col - 1)
		local detail = ("%s line %d, %q in %q"):format(vim.bo.filetype, row, token, line)
		assert(cell[1] == token:sub(i, i), "Grid/source mismatch: " .. detail)
		local fg = cell[2].foreground or normal
		assert((fg == expected) == (role:sub(1, 1) ~= "!"), ("%s expected %s, observed #%06x"):format(detail, role, fg))
	end
end

local function open_fixture(extension, rows)
	local name = vim.fn.tempname() .. "." .. extension
	local lines = {}
	for _, entry in ipairs(rows) do
		table.insert(lines, entry[1])
	end
	vim.fn.writefile(lines, name)
	vim.cmd.edit(vim.fn.fnameescape(name))
	vim.cmd("syntax sync fromstart")
end

local function check_fixture(extension, rows)
	open_fixture(extension, rows)
	settle()
	for row, entry in ipairs(rows) do
		for token, role in pairs(entry[2] or {}) do
			check_token(row, token, role)
		end
	end
	vim.cmd("bwipeout!")
end

local call, exit = "syntax.function", "syntax.exit"
local plain_call, plain_return = "!syntax.function", "!syntax.exit"
local same_lines = {
	{ "shelltask() { :; }" },
	{ 'shelltask "$@"', { shelltask = call } },
	{ [[printf '%s' \]] },
	{ 'shelltask "$@"', { shelltask = plain_call } },
	{ "return 0", { ["return"] = exit } },
	{ [[printf '%s' \]] },
	{ "return 0", { ["return"] = plain_return } },
}
for _, shell in ipairs({ "bash", "zsh" }) do
	local rows = { { "#!/usr/bin/env " .. shell } }
	if mode == "legacy" then
		vim.list_extend(rows, same_lines)
		vim.list_extend(rows, {
			{ "MODE=fast taskctl arg", { taskctl = call } },
			{ "printf ok; shelltask | probe && return 2", { shelltask = call, probe = call, ["return"] = exit } },
			{ "if shelltask; then return 3; fi", { shelltask = call, ["return"] = exit } },
			{ "( shelltask arg ); { return 0; }", { shelltask = call, ["return"] = exit } },
			{ "output=$(shelltask arg)", { shelltask = call } },
			{ 'case "$1" in' },
			{ "  return) : ;;", { ["return"] = plain_return } },
			{ "  *) shelltask ;;", { shelltask = call } },
			{ "esac" },
			{ [[printf '%s' escaped\; return]], { ["return"] = plain_return } },
			{ [[printf '%s' escaped\| shelltask]], { shelltask = plain_call } },
			{ [[printf '%s' trailing\\]] },
			{ "shelltask next", { shelltask = call } },
			{ "value='shelltask return'", { ["shelltask return"] = "syntax.string" } },
			{ "# shelltask; return 4", { ["shelltask; return 4"] = "syntax.comment" } },
			{ "cat <<'LITERAL'" },
			{ "shelltask return", { ["shelltask return"] = "syntax.string" } },
			{ "LITERAL" },
			{ "cat <<EXPANDED" },
			{ 'return "$name"', { ["return"] = "syntax.string" } },
			{ "EXPANDED" },
		})
		check_fixture(shell, rows)
	elseif mode == "missing-shfmt" then
		vim.list_extend(rows, {
			{ "shelltask() { :; }", { shelltask = call } },
			{ "shelltask arg", { shelltask = plain_call } },
			{ "return 0", { ["return"] = plain_return } },
			{ "printf '%s' 'shelltask return'", { ["shelltask return"] = "syntax.string" } },
		})
		check_fixture(shell, rows)
	elseif mode == "treesitter" then
		table.insert(rows, { "shelltask arg" })
		local function start_treesitter()
			vim.treesitter.start(0, shell)
			assert(vim.treesitter.highlighter.active[vim.api.nvim_get_current_buf()])
			vim.treesitter.get_parser(0, shell):parse()
			settle()
			-- Tree-sitter schedules its own redraw after parsing. A query capture
			-- can already exist while the native grid still shows the previous frame.
			local rendered, detail
			local visible = vim.wait(4000, function()
				rendered, detail = pcall(check_token, 2, "shelltask", call)
				return rendered
			end, 20)
			assert(visible, detail)
			local ns = vim.api.nvim_get_namespaces()["dotfiles.shell-command-position"]
			assert(
				not ns or #vim.api.nvim_buf_get_extmarks(0, ns, 0, -1, {}) == 0,
				"Legacy command marks override an active Tree-sitter highlighter"
			)
			vim.cmd("bwipeout!")
		end
		open_fixture(shell, rows)
		start_treesitter()
		if vim.fn.executable("shfmt") == 1 then
			open_fixture(shell, rows)
			settle()
			check_token(2, "shelltask", call)
			start_treesitter()
		end
	end
end

if mode == "legacy" then
	local doc = { { "shelltask and return in prose", { shelltask = "text", ["return"] = "text" } } }
	for _, shell in ipairs({ "bash", "zsh" }) do
		table.insert(doc, { "```" .. shell })
		vim.list_extend(doc, same_lines)
		table.insert(doc, { "```" })
	end
	check_fixture("md", doc)

	open_fixture("bash", { { "shelltask arg" }, { "return 1" } })
	settle()
	check_token(1, "shelltask", call)
	-- An incomplete edit invalidates the previous parse, then a repair turns
	-- exactly the same physical line from a command into a continued argument.
	vim.api.nvim_buf_set_lines(0, 0, 0, false, { "if" })
	settle()
	check_token(2, "shelltask", plain_call)
	vim.api.nvim_buf_set_lines(0, 0, 1, false, { [[printf '%s' \]] })
	settle()
	check_token(2, "shelltask", plain_call)
	check_token(3, "return", exit)
end

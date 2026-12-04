-- Isolated acceptance: python3 scripts/test-nvim-navigation.py --check code-actions
local checkout = vim.fn.getcwd()
local plugins = vim.env.NVIM_TEST_PLUGIN_ROOT or vim.fn.expand("~/.local/share/nvim/lazy")
vim.opt.runtimepath:prepend(checkout .. "/nvim")
vim.opt.runtimepath:append(plugins .. "/fzf-lua")
vim.opt.runtimepath:append(plugins .. "/nvim-treesitter/runtime")
vim.opt.runtimepath:append(assert(vim.env.NVIM_TEST_SITE, "Set NVIM_TEST_SITE to the compiled Lua parser site"))
vim.g.mapleader = ","
vim.o.hidden = true
vim.o.swapfile = false
vim.cmd("syntax on")
require("fzfconfig")
require("dotfiles-theme").setup()
local fzf = require("fzf-lua")
local root = vim.fn.tempname()
vim.fn.mkdir(root, "p")
local original = {
	"-- Source environment on directory change",
	'local label = "café" .. "old"',
	"local obsolete = true",
	"local function normalize(value)",
	'  if value == "" then',
	"    return label",
	"  end",
	"  return value",
	"end",
	"return normalize(label)",
}
local directive = "---@diagnostic disable: duplicate-set-field"
local source = root .. "/init.lua"
local other = root .. "/other.lua"
local other_original = { 'return "old"' }
vim.fn.writefile(other_original, other)
vim.fn.writefile(original, source)
vim.cmd.edit(vim.fn.fnameescape(source))
local source_buf = vim.api.nvim_get_current_buf()
local source_win = vim.api.nvim_get_current_win()
vim.bo.filetype = "lua"
local requested_range, resolved, javascript = nil, false, false
local function text_edit(line, start_col, end_line, end_col, text)
	return {
		range = { start = { line = line, character = start_col }, ["end"] = { line = end_line, character = end_col } },
		newText = text,
	}
end
local function action(title, uri, edits)
	return { title = title, edit = { changes = { [uri] = edits } } }
end
local client = assert(vim.lsp.start({
	name = "code-action-fixture",
	root_dir = root,
	cmd = function(dispatchers)
		local closing, request_id = false, 0
		return {
			request = function(method, params, callback)
				request_id = request_id + 1
				local result
				if method == "initialize" then
					result = {
						capabilities = { codeActionProvider = { resolveProvider = true }, positionEncoding = "utf-16" },
					}
				elseif method == "textDocument/codeAction" then
					requested_range = params.range
					local uri = params.textDocument.uri
					result = {
						{
							title = "Disable diagnostics in the workspace (duplicate-set-field).",
							command = "fixture.workspace",
						},
						action("Disable diagnostics on this line (duplicate-set-field).", uri, {
							text_edit(
								params.range.start.line,
								0,
								params.range.start.line,
								0,
								"---@diagnostic disable-next-line: duplicate-set-field\n"
							),
						}),
						action("Disable diagnostics in this file (duplicate-set-field).", uri, {
							text_edit(0, 0, 0, 0, directive .. "\n"),
						}),
						{
							title = "Update label and remove obsolete local",
							data = { uri = uri },
						},
						{
							title = "Update both source files",
							edit = {
								documentChanges = {
									{
										textDocument = { uri = uri, version = vim.NIL },
										edits = { text_edit(1, 25, 1, 28, "batch") },
									},
									{
										textDocument = { uri = vim.uri_from_fname(other), version = vim.NIL },
										edits = { text_edit(0, 8, 0, 11, "first") },
									},
									{
										textDocument = { uri = vim.uri_from_fname(other), version = vim.NIL },
										edits = { text_edit(0, 8, 0, 13, "ready") },
									},
								},
							},
						},
					}
					if javascript then
						result = { action("Update JavaScript label", uri, { text_edit(0, 15, 0, 18, "new") }) }
					end
				elseif method == "codeAction/resolve" then
					result = vim.deepcopy(params)
					if params.data then
						-- These are UTF-16 columns. The preceding é occupies two UTF-8 bytes.
						result.edit = {
							changes = {
								[params.data.uri] = {
									text_edit(1, 25, 1, 28, "new"),
									text_edit(2, 0, 3, 0, ""),
								},
							},
						}
						vim.defer_fn(function()
							resolved = true
							callback(nil, result)
						end, 50)
						return true, request_id
					end
				end
				vim.schedule(function()
					callback(nil, result)
				end)
				return true, request_id
			end,
			notify = function()
				return true
			end,
			is_closing = function()
				return closing
			end,
			terminate = function()
				closing = true
				vim.schedule(function()
					dispatchers.on_exit(0, 0)
				end)
			end,
		}
	end,
}))

local function window()
	return fzf.utils.fzf_winobj()
end
local function visible(winid)
	if not winid or not vim.api.nvim_win_is_valid(winid) then
		return ""
	end
	vim.cmd.redraw()
	local viewport = vim.api.nvim_win_call(winid, function()
		return { vim.fn.line("w0"), vim.fn.line("w$") }
	end)
	return table.concat(
		vim.api.nvim_buf_get_lines(vim.api.nvim_win_get_buf(winid), viewport[1] - 1, viewport[2], false),
		"\n"
	)
end
local function preview()
	local win = window()
	-- Native previews render inside fzf; builtin previews have their own window.
	return win and visible(win.preview_winid or win.fzf_winid) or ""
end
local function preview_buffer()
	local win = window()
	return win
			and win.preview_winid
			and vim.api.nvim_win_is_valid(win.preview_winid)
			and vim.api.nvim_win_get_buf(win.preview_winid)
		or nil
end
local function wait(predicate, message)
	assert(vim.wait(5000, predicate, 10), message .. "\n" .. preview() .. "\n" .. vim.fn.execute("messages"))
end
local function send(keys)
	vim.api.nvim_chan_send(vim.b[window().fzf_bufnr].terminal_job_id, keys)
end
local function unchanged()
	assert(
		vim.deep_equal(vim.api.nvim_buf_get_lines(source_buf, 0, -1, false), original),
		"Preview changed the source buffer"
	)
	assert(vim.deep_equal(vim.fn.readfile(source), original), "Code action unexpectedly wrote the source file")
end
local function open(columns, lines, entrypoint, query, marker)
	vim.o.columns, vim.o.lines = columns, lines
	vim.api.nvim_set_current_buf(source_buf)
	vim.api.nvim_buf_set_lines(source_buf, 0, -1, false, original)
	vim.bo[source_buf].modified = false
	vim.api.nvim_win_set_cursor(0, { 2, 0 })
	requested_range = nil
	entrypoint()
	wait(function()
		local win = window()
		return win and visible(win.fzf_winid):find(javascript and "Update JavaScript" or "Disable diagnostics", 1, true)
	end, "Code-action picker did not populate")
	send(query or "in this file")
	wait(function()
		return preview():find(marker or directive, 1, true)
	end, "Actual edit is not visible in the initial code-action preview")
	local buf = assert(preview_buffer(), "Source preview did not create a Neovim buffer")
	assert(buf ~= source_buf and vim.bo[buf].buftype == "nofile", "Preview reused an editing buffer")
	wait(function()
		return (vim.b[buf]._ft or vim.bo[buf].filetype) == vim.bo[source_buf].filetype
	end, "Preview lost the source language")
	assert(not vim.bo[buf].modifiable, "Preview is editable")
	local content = table.concat(vim.api.nvim_buf_get_lines(buf, 0, -1, false), "\n")
	assert(
		not content:find("diff --code-actions", 1, true) and not content:find("@@", 1, true),
		"Preview shows a unified patch"
	)
	unchanged()
end
local function token_cell(winid, row, text)
	local function sample(target)
		local buf = vim.api.nvim_win_get_buf(target)
		local line = vim.api.nvim_buf_get_lines(buf, row - 1, row, false)[1]
		local column = assert(line:find(text, 1, true), "Missing source token: " .. text)
		-- Enable native grid highlight inspection before the redraw, as in beads.lua.
		vim.api.nvim__inspect_cell(1, 0, 0)
		vim.cmd("redraw!")
		local position = vim.fn.screenpos(target, row, column)
		assert(position.row > 0 and position.col > 0, "Source token is outside the visible preview")
		local cell = vim.api.nvim__inspect_cell(1, position.row - 1, position.col - 1)
		assert(cell[1] == text:sub(1, 1), "Expected source token is not visible in the native grid")
		return cell[2]
	end
	if vim.api.nvim_win_get_config(winid).relative == "" then
		return sample(winid)
	end
	-- Headless Neovim's grid 1 excludes floating windows. Render the exact preview
	-- buffer (including its native highlighter and change marks) in a normal window.
	local saved_buf = vim.api.nvim_win_get_buf(source_win)
	local saved_view = vim.api.nvim_win_call(source_win, vim.fn.winsaveview)
	local saved_options = {}
	for _, option in ipairs({ "winhighlight", "cursorline", "cursorcolumn", "conceallevel", "concealcursor" }) do
		saved_options[option] = vim.wo[source_win][option]
	end
	local ok, result = xpcall(function()
		for option in pairs(saved_options) do
			vim.wo[source_win][option] = vim.wo[winid][option]
		end
		vim.api.nvim_win_set_buf(source_win, vim.api.nvim_win_get_buf(winid))
		vim.api.nvim_win_call(source_win, function()
			vim.fn.winrestview({ topline = 1, leftcol = 0 })
		end)
		return sample(source_win)
	end, debug.traceback)
	vim.api.nvim_win_set_buf(source_win, saved_buf)
	for option, value in pairs(saved_options) do
		vim.wo[source_win][option] = value
	end
	vim.api.nvim_win_call(source_win, function()
		vim.fn.winrestview(saved_view)
	end)
	assert(ok, result)
	return result
end
local function captures(buf, row, text)
	local line = vim.api.nvim_buf_get_lines(buf, row - 1, row, false)[1]
	local column = assert(line:find(text, 1, true)) - 1
	local result = {}
	for _, capture in ipairs(vim.treesitter.get_captures_at_pos(buf, row - 1, column)) do
		result[#result + 1] = capture.lang .. ":" .. capture.capture
	end
	table.sort(result)
	return result
end
local function source_colors(buf, row, reference, parser)
	local win = window().preview_winid
	if parser then
		wait(function()
			return vim.treesitter.highlighter.active[buf] ~= nil
		end, "Preview did not attach the source Tree-sitter highlighter")
		assert(
			vim.deep_equal(captures(buf, row, "new"), reference.captures),
			"Preview uses different native string captures"
		)
	else
		assert(not vim.treesitter.highlighter.active[buf], "Fallback fixture unexpectedly found a parser")
		assert(vim.bo[buf].syntax == "javascript", "Preview did not use native syntax fallback")
	end
	local string_style = token_cell(win, row, "new")
	assert(string_style.foreground == reference.string.foreground, "Change marker replaced the native string color")
	local keyword_style = token_cell(win, row, parser and "local" or "const")
	assert(keyword_style.foreground == reference.keyword.foreground, "Change marker replaced the native keyword color")
	local namespace = assert(vim.api.nvim_get_namespaces()["dotfiles-code-action-preview"])
	local background
	for _, mark in ipairs(vim.api.nvim_buf_get_extmarks(buf, namespace, 0, -1, { details = true })) do
		for _, name in ipairs({ mark[4].hl_group or false, mark[4].line_hl_group or false }) do
			if name then
				local style = vim.api.nvim_get_hl(0, { name = name, link = false })
				if style.bg then
					assert(not style.fg and not style.reverse, "Body change markers override source foregrounds")
					if mark[2] == row - 1 then
						background = style.bg
					end
				end
			end
		end
	end
	assert(background and string_style.background == background, "Changed source line has no visible background marker")
end
local function close(keys)
	local win = window()
	local main, preview_win = win.fzf_winid, win.preview_winid
	send(keys)
	wait(function()
		return not vim.api.nvim_win_is_valid(main) and (not preview_win or not vim.api.nvim_win_is_valid(preview_win))
	end, "Code-action picker did not close")
end
local function workflow()
	wait(function()
		return vim.lsp.get_client_by_id(client).initialized
	end, "Fixture LSP did not initialize")
	vim.o.columns, vim.o.lines = 160, 45
	vim.treesitter.start(source_buf, "lua")
	vim.treesitter.get_parser(source_buf, "lua"):parse()
	local reference = {
		string = token_cell(vim.api.nvim_get_current_win(), 2, "old"),
		keyword = token_cell(vim.api.nvim_get_current_win(), 2, "local"),
		captures = captures(source_buf, 2, "old"),
	}
	assert(#reference.captures > 0, "Source fixture did not use native Tree-sitter highlighting")
	open(160, 45, function()
		vim.cmd.normal(",ca")
	end)
	close("\r")
	local expected = vim.list_extend({ directive }, original)
	wait(function()
		return vim.deep_equal(vim.api.nvim_buf_get_lines(source_buf, 0, -1, false), expected)
	end, "Enter did not apply the selected code action")
	open(80, 24, vim.lsp.buf.code_action)
	close("\27")
	unchanged()
	open(80, 24, function()
		vim.cmd.normal("Vj,ca")
	end)
	assert(
		requested_range.start.line == 1 and requested_range["end"].line == 2,
		"Visual selection was lost in the code-action request"
	)
	close("\27")
	unchanged()
	open(160, 45, function()
		vim.cmd.normal(",ca")
	end, "Update label", 'local label = "café" .. "new"')
	assert(resolved, "Unresolved action was not asynchronously resolved before preview")
	local proposed = vim.deepcopy(original)
	proposed[2] = 'local label = "café" .. "new"'
	table.remove(proposed, 3)
	local buf = assert(preview_buffer())
	assert(
		vim.deep_equal(vim.api.nvim_buf_get_lines(buf, 0, -1, false), proposed),
		"Preview lost UTF-16 offsets or deleted source"
	)
	source_colors(buf, 2, reference, true)
	send("\t")
	wait(function()
		local before = preview_buffer()
		return before and vim.deep_equal(vim.api.nvim_buf_get_lines(before, 0, -1, false), original)
	end, "Tab did not show the original source and deleted line")
	unchanged()
	send("\t")
	wait(function()
		local after = preview_buffer()
		return after and vim.deep_equal(vim.api.nvim_buf_get_lines(after, 0, -1, false), proposed)
	end, "Tab did not restore the proposed source")
	close("\r")
	wait(function()
		return vim.deep_equal(vim.api.nvim_buf_get_lines(source_buf, 0, -1, false), proposed)
	end, "Resolved source edit was not applied correctly")

	assert(vim.fn.bufnr(other) == -1, "Second-file fixture was already opened")
	open(160, 45, function()
		fzf.lsp_code_actions({ fzf_opts = { ["--tiebreak"] = "index" } })
	end, "Update", 'local label = "café" .. "new"')
	-- Hold native parsing while real fzf input selects another action and pages it.
	local previewer = window()._previewer
	local delay, change_page = previewer.delay, previewer.change_page
	local paged_while_pending
	previewer.delay = 1000
	previewer.change_page = function(self, delta, entry_str)
		paged_while_pending = self.last_entry ~= self.selected_entry
		return change_page(self, delta, entry_str)
	end
	send("\27[B")
	wait(function()
		return previewer.last_entry
			and previewer.last_entry:find("Update both source files", 1, true)
			and previewer.last_entry ~= previewer.selected_entry
	end, "Action selection did not reach the delayed native preview")
	send("\t")
	wait(function()
		return paged_while_pending ~= nil
	end, "Tab did not reach the native preview action")
	previewer.delay, previewer.change_page = delay, change_page
	assert(paged_while_pending, "Tab did not arrive during the pending action selection")
	local first_page = vim.deepcopy(original)
	first_page[2] = 'local label = "café" .. "batch"'
	wait(function()
		local first = preview_buffer()
		return first and vim.deep_equal(vim.api.nvim_buf_get_lines(first, 0, -1, false), first_page)
	end, "Tab during a pending selection replaced the current action preview")
	send("\27n")
	wait(function()
		local second = preview_buffer()
		return second and vim.deep_equal(vim.api.nvim_buf_get_lines(second, 0, -1, false), { 'return "ready"' })
	end, "Alt-n did not show the complete second file with sequential edits")
	unchanged()
	assert(vim.deep_equal(vim.fn.readfile(other), other_original), "Second-file preview wrote the source file")
	local other_buf = vim.fn.bufnr(other)
	if other_buf >= 0 and vim.api.nvim_buf_is_loaded(other_buf) then
		assert(vim.deep_equal(vim.api.nvim_buf_get_lines(other_buf, 0, -1, false), other_original))
	end
	send("\27p")
	wait(function()
		local first = preview_buffer()
		return first and vim.deep_equal(vim.api.nvim_buf_get_lines(first, 0, -1, false), first_page)
	end, "Alt-p did not return to the complete first file")
	close("\27")
	unchanged()

	open(160, 45, vim.lsp.buf.code_action)
	send("\21workspace")
	wait(function()
		return preview():find("command:fixture.workspace", 1, true)
	end, "Resolved command-only action remained stuck resolving")
	unchanged()
	close("\27")

	-- A language without an installed parser must keep its ordinary Vim syntax.
	javascript = true
	original = { 'const label = "old";', "function status() { return label; }" }
	source = root .. "/status.js"
	vim.fn.writefile(original, source)
	vim.cmd.edit(vim.fn.fnameescape(source))
	source_buf = vim.api.nvim_get_current_buf()
	vim.bo.filetype = "javascript"
	assert(vim.lsp.buf_attach_client(source_buf, client))
	local fallback = {
		string = token_cell(vim.api.nvim_get_current_win(), 1, "old"),
		keyword = token_cell(vim.api.nvim_get_current_win(), 1, "const"),
	}
	open(160, 45, vim.lsp.buf.code_action, "JavaScript label", 'const label = "new";')
	source_colors(assert(preview_buffer()), 1, fallback, false)
	close("\27")
	unchanged()
end

local ok, err = xpcall(workflow, debug.traceback)
fzf.win.close()
local fixture_client = vim.lsp.get_client_by_id(client)
if fixture_client then
	fixture_client:stop(true)
end
-- The fixture transport schedules on_exit; finish it before editor teardown.
assert(
	vim.wait(3000, function()
		return vim.lsp.get_client_by_id(client) == nil
	end, 10),
	"Fixture LSP client did not finish shutdown"
)
vim.cmd.cd(vim.fn.fnameescape(checkout))
vim.fn.delete(root, "rf")
if not ok then
	io.stderr:write(err .. "\n")
	vim.cmd("cquit 1")
end
print("Code-action source previews preserve native syntax, apply resolved edits, and leave source unchanged on Escape")
vim.cmd("qa!")

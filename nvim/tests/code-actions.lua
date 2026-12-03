-- Isolated acceptance: python3 scripts/test-nvim-navigation.py --check code-actions
local checkout = vim.fn.getcwd()
local plugins = vim.env.NVIM_TEST_PLUGIN_ROOT or vim.fn.expand("~/.local/share/nvim/lazy")
vim.opt.runtimepath:prepend(checkout .. "/nvim")
vim.opt.runtimepath:append(plugins .. "/fzf-lua")
vim.g.mapleader = ","
vim.o.hidden = true
vim.o.swapfile = false
require("fzfconfig")
local fzf = require("fzf-lua")
local root = vim.fn.tempname()
vim.fn.mkdir(root, "p")
local original = {
	"-- Source environment on directory change",
	"function _G.SourceEnvOnDirChange()",
	"  return true",
	"end",
}
local directive = "---@diagnostic disable: duplicate-set-field"
local source = root .. "/init.lua"
vim.fn.writefile(original, source)
vim.cmd.edit(vim.fn.fnameescape(source))
local source_buf = vim.api.nvim_get_current_buf()
vim.bo.filetype = "lua"
local requested_range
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
					result = { capabilities = { codeActionProvider = true } }
				elseif method == "textDocument/codeAction" then
					requested_range = params.range
					result = {
						{
							title = "Disable diagnostics in the workspace (duplicate-set-field).",
							command = "fixture.workspace",
						},
						{
							title = "Disable diagnostics on this line (duplicate-set-field).",
							edit = {
								changes = {
									[params.textDocument.uri] = {
										{
											range = { start = params.range.start, ["end"] = params.range.start },
											newText = "---@diagnostic disable-next-line: duplicate-set-field\n",
										},
									},
								},
							},
						},
						{
							title = "Disable diagnostics in this file (duplicate-set-field).",
							edit = {
								changes = {
									[params.textDocument.uri] = {
										{
											range = {
												start = { line = 0, character = 0 },
												["end"] = { line = 0, character = 0 },
											},
											newText = directive .. "\n",
										},
									},
								},
							},
						},
					}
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
local function open(columns, lines, entrypoint)
	vim.o.columns, vim.o.lines = columns, lines
	vim.api.nvim_set_current_buf(source_buf)
	vim.api.nvim_buf_set_lines(source_buf, 0, -1, false, original)
	vim.bo[source_buf].modified = false
	vim.api.nvim_win_set_cursor(0, { 2, 0 })
	requested_range = nil
	entrypoint()
	wait(function()
		local win = window()
		return win and visible(win.fzf_winid):find("Disable diagnostics", 1, true)
	end, "Code-action picker did not populate")
	send("in this file")
	wait(function()
		return preview():find(directive, 1, true)
	end, "Actual edit is not visible in the initial code-action preview")
	unchanged()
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
end

local ok, err = xpcall(workflow, debug.traceback)
fzf.win.close()
vim.lsp.stop_client(client, true)
vim.cmd.cd(vim.fn.fnameescape(checkout))
vim.fn.delete(root, "rf")
if not ok then
	io.stderr:write(err .. "\n")
	vim.cmd("cquit 1")
end
print("Code-action edits stay visible, apply on Enter, and leave source unchanged on Escape")
vim.cmd("qa!")

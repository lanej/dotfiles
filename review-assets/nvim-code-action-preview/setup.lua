local repo = assert(vim.env.REVIEW_REPO)
local plugins = assert(vim.env.REVIEW_PLUGINS)
vim.opt.runtimepath:prepend(repo .. "/nvim")
vim.opt.runtimepath:prepend(assert(vim.env.NVIM_TEST_SITE))
vim.opt.runtimepath:append(plugins .. "/nvim-treesitter")
vim.opt.runtimepath:append(plugins .. "/fzf-lua")
vim.o.termguicolors = true
vim.o.swapfile = false
vim.o.number = true
vim.o.laststatus = 0
vim.o.showmode = false
vim.o.ruler = false
vim.o.signcolumn = "no"
vim.g.mapleader = ","
vim.cmd.colorscheme("dotfiles")
vim.cmd("syntax on")
dofile(assert(vim.env.REVIEW_CONFIG))
vim.cmd.edit(vim.fn.fnameescape(assert(vim.env.REVIEW_SOURCE)))
vim.bo.filetype = "lua"
local source_buf = vim.api.nvim_get_current_buf()
vim.treesitter.start(source_buf, "lua")
local source_lines = vim.api.nvim_buf_get_lines(source_buf, 0, -1, false)
local target_line
for i, line in ipairs(source_lines) do
	if line:find("function _G.SourceEnvOnDirChange", 1, true) then
		target_line = i
		break
	end
end
assert(target_line, "SourceEnvOnDirChange fixture is missing")
vim.api.nvim_win_set_cursor(0, { target_line, 0 })
vim.fn.winrestview({ topline = math.max(1, target_line - 8) })
local uri = vim.uri_from_bufnr(source_buf)
local function edit(line, text)
	return {
		changes = {
			[uri] = {
				{
					range = { start = { line = line, character = 0 }, ["end"] = { line = line, character = 0 } },
					newText = text,
				},
			},
		},
	}
end
local choices = {
	{
		title = "Disable diagnostics in the workspace (duplicate-set-field).",
		command = { title = "Configure diagnostic", command = "review.configure" },
	},
	{
		title = "Disable diagnostics on this line (duplicate-set-field).",
		edit = edit(target_line - 1, "---@diagnostic disable-next-line: duplicate-set-field\n"),
	},
	{
		title = "Disable diagnostics in this file (duplicate-set-field).",
		edit = edit(0, "---@diagnostic disable: duplicate-set-field\n"),
	},
}
local client_id = vim.lsp.start({
	name = "code-action-review-fixture",
	root_dir = vim.fn.getcwd(),
	cmd = function(dispatchers)
		local id, closing = 0, false
		return {
			request = function(method, _, callback)
				id = id + 1
				local response
				if method == "initialize" then
					response = { capabilities = { codeActionProvider = true } }
				elseif method == "textDocument/codeAction" then
					response = vim.deepcopy(choices)
				end
				vim.schedule(function()
					callback(nil, response)
				end)
				return true, id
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
})
assert(vim.wait(10000, function()
	return vim.lsp.get_client_by_id(client_id).initialized
end, 10), "Fixture language server did not initialize")
_G.review_source_buf = source_buf
_G.review_source_lines = source_lines
_G.review_target_line = target_line
vim.cmd.normal(",ca")

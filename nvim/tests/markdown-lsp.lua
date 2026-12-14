-- Run with the installed configuration from the repository:
-- nvim --headless -i NONE '+lua dofile("nvim/tests/markdown-lsp.lua")'
-- CI can supply the locked plugins and parsers without the unrelated editor plugins.
local fixture_tools = vim.env.NVIM_MARKDOWN_TEST_TOOLS
if fixture_tools then
	vim.opt.runtimepath:prepend(vim.fn.getcwd() .. "/nvim")
	vim.opt.runtimepath:prepend(fixture_tools .. "/site")
	vim.opt.runtimepath:append(fixture_tools .. "/plugins/markview.nvim")
	vim.opt.runtimepath:append(fixture_tools .. "/plugins/blink.cmp")
	vim.opt.runtimepath:append(fixture_tools .. "/plugins/nvim-lspconfig")
	vim.cmd("filetype on")
	require("dotfiles-theme").setup()
	local spec = require("markview-spec")
	assert(not spec.lazy and not spec.ft, "Markview is externally lazy-loaded again")
	spec.init()
	require("blink.cmp").setup({
		fuzzy = { implementation = "lua" },
		sources = { default = { "lsp", "buffer" } },
		completion = { list = { selection = { preselect = false, auto_insert = false } } },
	})
	require("markview").setup(spec.opts())
	vim.cmd("runtime plugin/markview.lua")
	local config = assert(require("lspconfig-spec").opts.servers.marksman, "Marksman must be configured")
	config.capabilities = require("blink.cmp").get_lsp_capabilities(config.capabilities)
	vim.lsp.config("marksman", config)
	vim.lsp.enable("marksman")
end

local root = vim.fn.tempname()
local source = {
	"# Source note",
	"",
	"<kbd>Ctrl</kbd> and **Markdown**",
	"",
	"[[base]]",
	"[[render]]",
}

local function finish(ok, err)
	vim.fn.delete(root, "rf")
	if not ok then
		io.stderr:write(tostring(err) .. "\n")
		vim.cmd.cquit(1)
	else
		print("Marksman and Blink completion passed with Markview disabled and enabled")
		vim.cmd("qa!")
	end
end

local function complete(blink, buf, line, prefix, expected)
	assert(vim.api.nvim_get_mode().mode == "i", "Completion test did not enter Insert mode")
	assert(vim.deep_equal(vim.api.nvim_win_get_cursor(0), { line, #prefix }), "Wrong completion position")
	blink.show()
	local found = vim.wait(10000, function()
		for _, item in ipairs(blink.get_items()) do
			if item.source_id == "lsp" and item.label:lower():find(expected, 1, true) then
				return blink.is_menu_visible()
			end
		end
		return false
	end, 20)
	local items = vim.tbl_map(function(item)
		return tostring(item.source_id) .. ":" .. item.label
	end, blink.get_items())
	assert(found, "Blink did not display the Marksman candidate " .. expected .. "; items: " .. vim.inspect(items))
	assert(
		vim.deep_equal(source, vim.api.nvim_buf_get_lines(buf, 0, -1, false)),
		"Opening completion or rendering changed the Markdown source"
	)
	-- Blink hides asynchronously. Do not start the next completion while the menu is open.
	blink.hide()
	local closed = vim.wait(2000, function()
		return not blink.is_visible()
	end, 10)
	assert(closed, "Blink did not close the completion menu")
end

local function start()
	vim.o.columns = 120
	vim.o.lines = 40
	assert(vim.fn.executable("marksman") == 1, "Install Marksman before running the integration test")
	vim.fn.mkdir(root .. "/.lancedb", "p")
	vim.fn.writefile({}, root .. "/.marksman.toml")
	vim.fn.writefile({ "# baseline-note" }, root .. "/baseline-note.md")
	vim.fn.writefile({ "# rendered-note" }, root .. "/rendered-note.md")
	local path = root .. "/source.md"
	vim.fn.writefile(source, path)
	vim.cmd.edit(vim.fn.fnameescape(path))
	local buf = vim.api.nvim_get_current_buf()
	assert(vim.bo[buf].filetype == "markdown", "Markdown filetype detection did not run")
	assert(vim.lsp.is_enabled("marksman"), "Marksman is not enabled")
	assert(
		vim.wait(20000, function()
			local client = vim.lsp.get_clients({ name = "marksman", bufnr = buf })[1]
			return client and client.initialized
		end, 50),
		"Marksman did not initialize on a normal Markdown file; see " .. vim.lsp.log.get_filename()
	)
	local clients = vim.lsp.get_clients({ name = "marksman", bufnr = buf })
	assert(#clients == 1, "More than one Marksman client attached")
	assert(clients[1].config.root_dir == root, "Marksman selected the wrong workspace")
	assert(
		#vim.lsp.get_clients({ name = "pkm-lsp", bufnr = buf }) == 0,
		"Legacy PKM LSP attached instead of using Marksman exclusively"
	)
	assert(
		vim.wait(5000, function()
			return require("markview.state").buf_attached(buf)
		end, 10),
		"Markview did not attach alongside Marksman"
	)
	vim.cmd("Markview render")
	local namespace = assert(vim.api.nvim_get_namespaces()["markview/markdown"], "Missing Markview namespace")
	assert(#vim.api.nvim_buf_get_extmarks(buf, namespace, 0, -1, {}) > 0, "Markview did not render Markdown")
	assert(
		vim.deep_equal(source, vim.api.nvim_buf_get_lines(buf, 0, -1, false)),
		"Rendering changed the original document"
	)
	local blink = require("blink.cmp")
	local function phase(callback)
		vim.defer_fn(function()
			local ok, err = xpcall(callback, debug.traceback)
			if not ok then
				finish(false, err)
			end
		end, 50)
	end
	vim.cmd("Markview disable")
	vim.api.nvim_win_set_cursor(0, { 5, #"[[base" })
	vim.cmd.startinsert()
	phase(function()
		complete(blink, buf, 5, "[[base", "baseline-note")
		vim.cmd.stopinsert()
		-- Enter Insert mode anew after the first menu closes and the renderer is enabled.
		phase(function()
			assert(vim.api.nvim_get_mode().mode == "n", "First completion did not leave Insert mode")
			vim.cmd("Markview enable")
			assert(require("markview.state").get_buffer_state(buf, false).enable, "Markview did not re-enable")
			vim.cmd("Markview render")
			assert(#vim.api.nvim_buf_get_extmarks(buf, namespace, 0, -1, {}) > 0, "Markview did not redraw")
			vim.api.nvim_win_set_cursor(0, { 6, #"[[render" })
			vim.cmd.startinsert()
			phase(function()
				complete(blink, buf, 6, "[[render", "rendered-note")
				assert(
					vim.lsp.get_clients({ name = "marksman", bufnr = buf })[1].id == clients[1].id,
					"Changing the renderer replaced the language server"
				)
				finish(true)
			end)
		end)
	end)
end

vim.api.nvim_create_autocmd("VimEnter", {
	once = true,
	callback = function()
		-- Open the document outside VimEnter so FileType and BufEnter handlers can run.
		vim.schedule(function()
			local ok, err = xpcall(start, debug.traceback)
			if not ok then
				finish(false, err)
			end
		end)
	end,
})

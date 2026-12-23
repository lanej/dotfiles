vim.keymap.set("n", "K", function()
	vim.lsp.buf.hover()
end, {
	noremap = true,
	silent = true,
})
-- go to errors first, warnings second
vim.keymap.set("n", "<c-p>", function()
	vim.diagnostic.jump({ count = -1 })
end, {
	noremap = true,
	silent = true,
})
vim.keymap.set("n", "<c-n>", function()
	vim.diagnostic.jump({ count = 1 })
end, {
	noremap = true,
	silent = true,
})

vim.keymap.set("n", "<space>wa", vim.lsp.buf.add_workspace_folder, { noremap = true, silent = true })
vim.keymap.set("n", "<space>wr", vim.lsp.buf.remove_workspace_folder, { noremap = true, silent = true })

-- There is no :LspRestart here (this config uses the native vim.lsp.enable()
-- API, not nvim-lspconfig's commands), so stop each attached client and
-- restart it from its own captured config.
vim.keymap.set("n", "<leader>lr", function()
	local bufnr = vim.api.nvim_get_current_buf()
	local clients = vim.lsp.get_clients({ bufnr = bufnr })
	if #clients == 0 then
		vim.notify("lsp: no clients attached", vim.log.levels.WARN)
		return
	end
	local configs = {}
	for _, client in ipairs(clients) do
		table.insert(configs, client.config)
		client:stop(true)
	end
	vim.defer_fn(function()
		for _, config in ipairs(configs) do
			vim.lsp.start(config, { bufnr = bufnr })
		end
		vim.notify("lsp: restarted", vim.log.levels.INFO)
	end, 300)
end, { noremap = true, silent = true, desc = "Restart LSP clients for buffer" })

-- Let the server resolve symbols. Ignore late replies after the cursor moves.
local group = vim.api.nvim_create_augroup("DotfilesReferences", { clear = true })
local pending
local function clear(event)
	if pending and pending.buf == event.buf then
		pending = nil
		vim.lsp.util.buf_clear_references(event.buf)
	end
end

vim.api.nvim_create_autocmd({ "CursorMoved", "InsertEnter", "BufLeave", "LspDetach", "TextChanged" }, {
	group = group,
	callback = clear,
})
vim.api.nvim_create_autocmd("CursorHold", {
	group = group,
	callback = function(event)
		clear(event)
		local method = "textDocument/documentHighlight"
		local client = vim.lsp.get_clients({ bufnr = event.buf, method = method })[1]
		if not client then
			return
		end
		local params = vim.lsp.util.make_position_params(0, client.offset_encoding)
		pending = event
		client:request(method, params, function(err, refs)
			if err or not refs or pending ~= event then
				return
			end
			-- Keep the occurrence under the cursor unshaded.
			local others = vim.tbl_filter(function(ref)
				local range = ref.range
				local pos = params.position
				return range.start.line > pos.line
					or range["end"].line < pos.line
					or (range.start.line == pos.line and range.start.character > pos.character)
					or (range["end"].line == pos.line and range["end"].character <= pos.character)
			end, refs)
			vim.lsp.util.buf_highlight_references(event.buf, others, client.offset_encoding)
		end, event.buf)
	end,
})

local import_servers = { pylsp = true, ts_ls = true, gopls = true, rust_analyzer = true }
vim.api.nvim_create_autocmd("LspAttach", {
	group = vim.api.nvim_create_augroup("DotfilesImports", { clear = true }),
	callback = function(event)
		local client = vim.lsp.get_client_by_id(event.data.client_id)
		if client and import_servers[client.name] then
			require("import-highlights")(client, event.buf)
		end
	end,
})

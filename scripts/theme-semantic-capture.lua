-- Capture an actual server legend and full semantic token response from a
-- standalone ASCII fixture. No user's Neovim config or inlay-hint settings.
local function required(name)
	local value = vim.env[name]
	assert(value and value ~= "", "missing " .. name)
	return value
end

local function capture()
	local provider = required("SEMANTIC_PROVIDER")
	local project = required("SEMANTIC_PROJECT_DIR")
	local source = required("SEMANTIC_PROJECT_FILE")
	local binary = required("SEMANTIC_LSP_BIN")
	local output = required("SEMANTIC_OUTPUT")
	assert(vim.fn.executable(binary) == 1, "language server not executable: " .. binary)

	vim.cmd("filetype on")
	vim.cmd("syntax on")
	vim.opt.termguicolors = true
	local theme_file = vim.env.SEMANTIC_THEME_FILE
	if theme_file and theme_file ~= "" then
		local theme = dofile(theme_file)
		for group, style in pairs(theme.highlights) do
			vim.api.nvim_set_hl(0, group, style)
		end
	end
	-- Use the checked-in production queries, including Rust constructor and exit
	-- specificity, rather than testing only Neovim bundled Tree-sitter queries.
	local query_root = vim.env.SEMANTIC_QUERY_ROOT
	if query_root and query_root ~= "" then
		vim.opt.runtimepath:prepend(query_root)
		vim.opt.runtimepath:append(query_root .. "/after")
	end
	local parser_site = vim.env.THEME_TREESITTER_SITE
	if parser_site and parser_site ~= "" then
		vim.opt.runtimepath:append(parser_site)
	end
	vim.cmd.cd(vim.fn.fnameescape(project))
	vim.cmd.edit(vim.fn.fnameescape(source))
	local bufnr = vim.api.nvim_get_current_buf()
	local language = vim.bo[bufnr].filetype
	assert(language == "rust" or language == "go", "unexpected filetype: " .. language)
	if parser_site and parser_site ~= "" then
		vim.treesitter.start(bufnr, language)
	end
	local rust_format
	if language == "rust" and query_root and query_root ~= "" then
		-- Exercise the installed refinement exactly as a real Rust buffer does.
		rust_format = dofile(query_root .. "/lua/rust-format-interpolation.lua")
		rust_format.attach(bufnr)
	end
	local client_id = vim.lsp.start({
		name = provider,
		cmd = { binary },
		root_dir = project,
		settings = provider == "gopls" and { gopls = { semanticTokens = true } } or nil,
	}, { bufnr = bufnr })
	assert(client_id, "failed to start " .. provider)
	local attached = vim.wait(30000, function()
		local client = vim.lsp.get_client_by_id(client_id)
		return client and client.initialized and vim.lsp.buf_is_attached(bufnr, client_id)
	end, 100)
	assert(attached, "server did not initialize/attach: " .. provider)
	local client = assert(vim.lsp.get_client_by_id(client_id))
	local advertised =
		assert(client.server_capabilities.semanticTokensProvider, "server has no semanticTokensProvider: " .. provider)
	local legend = assert(advertised.legend, "server did not advertise a semantic legend")
	assert(advertised.full, "server does not advertise full semantic tokens")

	local result
	for _ = 1, 5 do
		local response, err = client:request_sync("textDocument/semanticTokens/full", {
			textDocument = { uri = vim.uri_from_bufnr(bufnr) },
		}, 30000, bufnr)
		assert(not err, vim.inspect(err))
		assert(response and not response.err, "semanticTokens/full failed: " .. vim.inspect(response))
		result = response.result
		if result and result.data and #result.data > 0 then
			break
		end
		vim.wait(1000, function()
			return false
		end, 100)
	end
	assert(result and result.data and #result.data > 0, "server returned no semantic token data")
	local lines = vim.api.nvim_buf_get_lines(bufnr, 0, -1, false)
	local tokens = {}
	local line, start = 0, 0
	for index = 1, #result.data, 5 do
		local dl, ds, length, kind, mask = unpack(result.data, index, index + 4)
		line = line + dl
		start = (dl == 0 and start or 0) + ds
		local text = assert(lines[line + 1], "token outside fixture")
		-- The fixture deliberately contains ASCII only (LSP UTF-16 offsets == bytes).
		local modifiers = {}
		for offset, modifier in ipairs(legend.tokenModifiers) do
			if bit.band(mask, bit.lshift(1, offset - 1)) ~= 0 then
				table.insert(modifiers, modifier)
			end
		end
		table.insert(tokens, {
			line = line,
			column = start,
			text = text:sub(start + 1, start + length),
			type = assert(legend.tokenTypes[kind + 1], "invalid semantic type index"),
			modifiers = modifiers,
		})
	end
	-- Verify Neovim's own LSP semantic highlighter consumes the response, not
	-- just that the server can answer a raw RPC.
	vim.lsp.semantic_tokens.enable(true, { bufnr = bufnr, client_id = client_id })
	vim.lsp.semantic_tokens.force_refresh(bufnr)
	local rendered = vim.wait(15000, function()
		for _, token in ipairs(tokens) do
			local current = vim.lsp.semantic_tokens.get_at_pos(bufnr, token.line, token.column)
			if current and #current > 0 then
				return true
			end
		end
		return false
	end, 100)
	assert(rendered, "Neovim did not activate semantic token highlighting")
	for _, token in ipairs(tokens) do
		local current = vim.lsp.semantic_tokens.get_at_pos(bufnr, token.line, token.column) or {}
		token.native_types = vim.tbl_map(function(item)
			return item.type
		end, current)
		local ok_inspect, inspection = pcall(vim.inspect_pos, bufnr, token.line, token.column)
		if ok_inspect and inspection then
			token.highlight_groups = vim.tbl_map(function(item)
				local group = item.hl_group or (item.opts and item.opts.hl_group) or ""
				local style = group ~= "" and vim.api.nvim_get_hl(0, { name = group, link = false }) or {}
				return {
					group = group,
					priority = item.opts and item.opts.priority or 0,
					foreground = style.fg and string.format("#%06X", style.fg) or nil,
				}
			end, inspection.semantic_tokens or {})
			token.treesitter_captures = vim.tbl_map(function(item)
				return item.capture or item.hl_group or ""
			end, inspection.treesitter or {})
		end
	end
	local data = {
		provider = provider,
		language = language,
		version = client.server_info and client.server_info.version or "unknown",
		legend = legend,
		tokens = tokens,
	}
	-- Optional real TUI capture: leave the editor on screen after the server has
	-- applied semantic extmarks. The PTY harness records actual terminal cells.
	local preview_ready = vim.env.SEMANTIC_REVIEW_READY
	if preview_ready and preview_ready ~= "" then
		vim.opt.number = true
		vim.opt.relativenumber = false
		vim.opt.signcolumn = "yes"
		vim.opt.wrap = false
		vim.opt.foldenable = false
		vim.opt.cursorline = false
		vim.opt.laststatus = 2
		vim.opt.showmode = false
		vim.opt.ruler = false
		vim.opt.statusline = " Rust semantic fixture | Sage Midnight | rust-analyzer %=%l:%c "
		vim.api.nvim_win_set_cursor(0, { 3, 0 })
		vim.cmd("redraw!")
		local script = vim.fn.fnamemodify(debug.getinfo(1, "S").source:sub(2), ":h")
		local snapshot = dofile(script .. "/theme-semantic-source-contract.lua")(bufnr, lines, tokens)
		data.refined_tokens = rust_format and rust_format.tokens(bufnr) or {}
		for key, value in pairs(snapshot) do
			data[key] = value
		end
		-- Save the structured capture before the PTY observer sees ready.
		vim.fn.writefile({ vim.json.encode(data) }, output)
		vim.fn.writefile({}, preview_ready)
	else
		vim.fn.writefile({ vim.json.encode(data) }, output)
	end
end

local ok, err = pcall(capture)
if not ok then
	vim.api.nvim_err_writeln("semantic capture: " .. tostring(err))
	vim.cmd("cquit 1")
elseif not (vim.env.SEMANTIC_REVIEW_READY and vim.env.SEMANTIC_REVIEW_READY ~= "") then
	vim.cmd("qa!")
end

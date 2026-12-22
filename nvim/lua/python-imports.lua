local api = vim.api
local ts = vim.treesitter
local ns = api.nvim_create_namespace("python-imports")
local method = "textDocument/documentSymbol"

-- Jedi reports the whole import statement for every symbol, using the local
-- binding for aliases. Keep each statement separate even when names repeat.
local function imports(buf, parser)
	local tree = parser:parse()[1]
	local query = ts.query.parse("python", "(import_from_statement) @import")
	local statements = {}
	for _, node in query:iter_captures(tree:root(), buf) do
		local row, col = node:start()
		-- Jedi counts characters, while Tree-sitter and extmarks count bytes.
		if col > 0 then
			col = vim.str_utfindex(api.nvim_buf_get_lines(buf, row, row + 1, false)[1], "utf-32", col)
		end
		local bindings = {}
		for _, item in ipairs(node:field("name")) do
			local name = item:field("name")[1] or item
			local alias = item:field("alias")[1]
			local ranges = { { name:range() } }
			if alias then
				table.insert(ranges, { alias:range() })
			end
			bindings[ts.get_node_text(alias or name, buf)] = ranges
		end
		if next(bindings) then
			statements[row .. ":" .. col] = { source = ts.get_node_text(node, buf), bindings = bindings }
		end
	end
	return statements
end

local function highlight(buf, statements, symbols)
	for _, symbol in ipairs(symbols) do
		if symbol.kind == vim.lsp.protocol.SymbolKind.Function and symbol.location then
			local start = symbol.location.range.start
			local statement = statements[start.line .. ":" .. start.character]
			for _, range in ipairs(statement and statement.bindings[symbol.name] or {}) do
				api.nvim_buf_set_extmark(buf, ns, range[1], range[2], {
					end_row = range[3],
					end_col = range[4],
					hl_group = "@function.python",
					priority = vim.hl.priorities.semantic_tokens,
				})
			end
		end
	end
end

return function(client, buf)
	if client.server_capabilities.semanticTokensProvider or not client:supports_method(method, buf) then
		return
	end
	local parser = ts.get_parser(buf, "python")
	if not parser then
		return
	end

	local current, scanned_tick
	local function refresh(event)
		local tick = api.nvim_buf_get_changedtick(buf)
		if event and event.event == "BufReadPost" then
			current = nil
		elseif tick == scanned_tick then
			return
		end
		scanned_tick = tick
		local statements = imports(buf, parser)
		-- Avoid asking Jedi to resolve the whole file on ordinary body edits.
		if vim.deep_equal(current, statements) then
			return
		end
		current = statements
		api.nvim_buf_clear_namespace(buf, ns, 0, -1)
		if not next(statements) then
			return
		end
		local params = { textDocument = vim.lsp.util.make_text_document_params(buf) }
		client:request(method, params, function(err, symbols)
			if current ~= statements or not api.nvim_buf_is_loaded(buf) then
				return
			end
			if err or not symbols then
				current, scanned_tick = nil, nil
				return
			end
			-- The buffer may have changed while the request was in flight.
			if tick ~= api.nvim_buf_get_changedtick(buf) then
				refresh()
			end
			if current == statements then
				highlight(buf, statements, symbols)
			end
		end, buf)
	end

	local changes = api.nvim_create_autocmd({ "CursorHold", "BufReadPost", "BufWritePost" }, {
		buffer = buf,
		callback = refresh,
	})
	api.nvim_create_autocmd("LspDetach", {
		buffer = buf,
		callback = function(event)
			if event.data.client_id == client.id then
				current = nil
				api.nvim_del_autocmd(changes)
				api.nvim_buf_clear_namespace(buf, ns, 0, -1)
				return true
			end
		end,
	})
	refresh()
end

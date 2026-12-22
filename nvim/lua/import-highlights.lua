local api = vim.api
local ts = vim.treesitter
local collect = require("import-bindings")
local ns = api.nvim_create_namespace("import-highlights")
local method = "textDocument/documentSymbol"
local imported = "DotfilesImportedFunction"
local alias = "DotfilesImportAlias"
local kind = vim.lsp.protocol.SymbolKind

local function mark(buf, node, group)
	local row, col, last, finish = node:range()
	api.nvim_buf_set_extmark(buf, ns, row, col, {
		end_row = last,
		end_col = finish,
		hl_group = group,
		priority = vim.hl.priorities.semantic_tokens + (group == alias and 5 or 4),
	})
end

-- Follow only a namespace path, never the result of a call or subscript.
local function qualified(buf, receiver)
	local path = receiver:parent()
	while path:parent() and path:parent():type() == path:type() do
		path = path:parent()
	end
	local target = path:field("attribute")[1] or path:field("property")[1] or path:field("name")[1]
	local parent = path:parent()
	if parent and parent:type() == "generic_function" then
		path, parent = parent, parent:parent()
	end
	if target and parent and parent:field("function")[1] == path then
		mark(buf, target, imported)
	end
end

local function paint(buf, bindings, symbols)
	api.nvim_buf_clear_namespace(buf, ns, 0, -1)
	for _, entry in ipairs(bindings) do
		local symbol = symbols[entry.key]
		local fn = symbol == kind.Function or (not entry.key and entry.called and not entry.module)
		local module = entry.module or (symbol == kind.Module and entry.qualified)
		local group = fn and imported or module and "DotfilesModule"
		if group then
			mark(buf, entry.binding, group)
			if entry.alias and entry.name then
				mark(buf, entry.name, group)
			end
		end
		if entry.alias then
			mark(buf, entry.alias, alias)
		end
		for _, use in ipairs(entry.uses) do
			if entry.alias then
				mark(buf, use.node, alias)
			end
			if group and (not use.receiver or module) then
				mark(buf, use.node, group)
			end
			if use.receiver and (module or use.node:parent():type() == "scoped_identifier") then
				qualified(buf, use.node)
			end
		end
	end
end

-- Only gopls can reliably distinguish package.Func from a method on a
-- shadowing variable. Import paths don't necessarily end in the package name.
local function go_function(event)
	local token = event.data.token
	if token.type ~= "function" or token.modifiers.definition then
		return
	end
	local node = ts.get_node({ bufnr = event.buf, pos = { token.line, token.start_col } })
	local parent = node and node:parent()
	if not parent or parent:type() ~= "selector_expression" then
		return
	end
	local operand = parent:field("operand")[1]
	if not operand or operand:type() ~= "identifier" then
		return
	end
	local row, col = operand:start()
	for _, receiver in ipairs(vim.lsp.semantic_tokens.get_at_pos(event.buf, row, col) or {}) do
		if receiver.type == "namespace" and receiver.client_id == event.data.client_id then
			vim.lsp.semantic_tokens.highlight_token(token, event.buf, event.data.client_id, imported)
			return
		end
	end
end

local function attach(client, buf, parser)
	local current, scanned_tick, bindings
	local symbols = {}
	local function refresh(event)
		local tick = api.nvim_buf_get_changedtick(buf)
		if event and event.event == "BufReadPost" then
			current = nil
		elseif tick == scanned_tick then
			return
		end
		scanned_tick = tick
		local statements
		bindings, statements = collect(buf, parser)
		-- Only Python needs a symbol request. Reuse the answer across body edits.
		if vim.deep_equal(current, statements) then
			paint(buf, bindings, symbols)
			return
		end
		current, symbols = statements, {}
		paint(buf, bindings, symbols)
		if not next(statements) or not client:supports_method(method, buf) then
			return
		end
		client:request(method, { textDocument = vim.lsp.util.make_text_document_params(buf) }, function(err, result)
			if current ~= statements or not api.nvim_buf_is_loaded(buf) then
				return
			end
			if err or not result then
				current, scanned_tick = nil, nil
				return
			end
			for _, symbol in ipairs(result) do
				if symbol.location then
					local pos = symbol.location.range.start
					local key = pos.line .. ":" .. pos.character
					if statements[key] then
						symbols[key .. ":" .. symbol.name] = symbol.kind
					end
				end
			end
			if scanned_tick ~= api.nvim_buf_get_changedtick(buf) then
				refresh()
			else
				paint(buf, bindings, symbols)
			end
		end, buf)
	end

	local tokens
	if parser:lang() == "go" then
		tokens = api.nvim_create_autocmd("LspTokenUpdate", { buffer = buf, callback = go_function })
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
				if tokens then
					api.nvim_del_autocmd(tokens)
				end
				api.nvim_buf_clear_namespace(buf, ns, 0, -1)
				return true
			end
		end,
	})
	refresh()
end

return function(client, buf)
	local lang = ts.language.get_lang(vim.bo[buf].filetype)
	if not vim.list_contains({ "python", "typescript", "tsx", "go", "rust" }, lang) then
		return
	end
	local parser = ts.get_parser(buf)
	if parser and ts.query.get(lang, "locals") and ts.query.get(lang, "imports") then
		attach(client, buf, parser)
	end
end

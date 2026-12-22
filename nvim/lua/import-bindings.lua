local ts = vim.treesitter

-- Jedi reports the statement start and local name, even for multiline imports.
-- Its columns count code points, while Tree-sitter counts bytes.
local function statement_key(node, buf)
	local row, col = node:start()
	if col > 0 then
		col = vim.str_utfindex(vim.api.nvim_buf_get_lines(buf, row, row + 1, false)[1], "utf-32", col)
	end
	return row .. ":" .. col
end

local receiver_field = {
	attribute = "object",
	member_expression = "object",
	selector_expression = "operand",
	scoped_identifier = "path",
}

-- A name elsewhere on a line (e.g. in a comment) is only a reason to query
-- that row. Tree-sitter still decides what is a binding, scope or use.
local function visit_candidates(buf, root, lang, wanted, visit)
	local locals = ts.query.get(lang, "locals")
	for i, line in ipairs(vim.api.nvim_buf_get_lines(buf, 0, -1, false)) do
		for word in line:gmatch("[%w_$\128-\255]+") do
			if wanted[word] then
				for id, node in locals:iter_captures(root, buf, i - 1, i) do
					local role = locals.captures[id]
					local first, start, last, finish = node:range()
					local name = first == last and line:sub(start + 1, finish)
					if role == "local.scope" or wanted[name] then
						visit(role, node, name)
					end
				end
				break
			end
		end
	end
end

-- Resolve against the nearest scope after collecting all declarations. A
-- parameter or assignment can shadow an import even on a different line.
local function resolve(buf, root, lang, bindings, wanted)
	local scopes = { [root:id()] = {} }
	local uses = {}
	local function enclosing(node, name)
		while node do
			local scope = scopes[node:id()]
			if scope and (not name or scope[name] ~= nil) then
				return scope
			end
			node = node:parent()
		end
	end

	visit_candidates(buf, root, lang, wanted, function(role, node, name)
		if role == "local.scope" then
			-- Python's import statements also have a query-local scope.
			if not node:type():find("import") then
				scopes[node:id()] = scopes[node:id()] or {}
			end
			return
		end
		local parent = node:parent()
		if role == "local.reference" and node:type() == "identifier" then
			local field = receiver_field[parent:type()] or "function"
			if parent:field(field)[1] == node then
				table.insert(uses, { name = name, node = node, receiver = field ~= "function" })
			elseif parent:type() == "decorator" or parent:type() == "argument_list" or parent:type() == "arguments" then
				table.insert(uses, { name = name, node = node, value = true })
			end
		elseif
			role:match("^local%.definition")
			and role ~= "local.definition.import"
			and role ~= "local.definition.field"
			and role ~= "local.definition.namespace"
		then
			if role == "local.definition.function" and scopes[parent:id()] then
				parent = parent:parent()
			end
			enclosing(parent)[name] = false
		end
	end)

	for _, entry in ipairs(bindings) do
		local names = enclosing(entry.binding:parent())
		if names[entry.text] == nil then
			names[entry.text] = entry
		else
			-- Conflicting bindings in a single scope are ambiguous.
			names[entry.text] = false
		end
	end
	for _, use in ipairs(uses) do
		local names = enclosing(use.node:parent(), use.name)
		local entry = names and names[use.name]
		if entry then
			table.insert(entry.uses, use)
			entry.called = entry.called or not (use.receiver or use.value)
			entry.qualified = entry.qualified or use.receiver
		end
	end
end

return function(buf, parser)
	local lang = parser:lang()
	local query = ts.query.get(lang, "imports")
	local root = parser:parse()[1]:root()
	local bindings, wanted, statements = {}, {}, {}
	for _, match in query:iter_matches(root, buf) do
		local entry = {}
		for id, nodes in pairs(match) do
			entry[query.captures[id]] = nodes[1]
		end
		entry.module = entry.module or entry["module.alias"]
		entry.alias = entry.alias or entry["module.alias"]
		entry.binding = entry.alias or entry.module or entry.name
		entry.text = ts.get_node_text(entry.binding, buf)
		entry.uses = {}
		if entry.statement then
			local key = statement_key(entry.statement, buf)
			statements[key] = statements[key] or ts.get_node_text(entry.statement, buf)
			entry.key = key .. ":" .. entry.text
		end
		wanted[entry.text] = true
		table.insert(bindings, entry)
	end
	if #bindings > 0 then
		resolve(buf, root, lang, bindings, wanted)
	end
	return bindings, statements
end

local function is_field(parent, name, node)
	return parent:field(name)[1] == node
end

local function next_code_sibling(node)
	local sibling = node:next_sibling()
	while sibling and sibling:extra() do
		sibling = sibling:next_sibling()
	end
	return sibling
end

-- Walk only edges that pass the expression's value through to the enclosing
-- expression. Encountering a statement, argument, or condition ends the walk.
local function is_returned(node)
	while node do
		local parent = node:parent()
		if not parent then
			return false
		end
		local kind = parent:type()
		if kind == "return_expression" or kind == "async_block" then
			return true
		elseif kind == "function_item" or kind == "closure_expression" then
			return is_field(parent, "body", node)
		elseif kind == "block" then
			local sibling = next_code_sibling(node)
			if not sibling or sibling:type() ~= "}" then
				return false
			end
		elseif kind == "expression_statement" then
			-- Tree-sitter also wraps semicolon-free block expressions in this node.
			if next_code_sibling(node) then
				return false
			end
		elseif kind == "if_expression" then
			if not (is_field(parent, "consequence", node) or is_field(parent, "alternative", node)) then
				return false
			end
		elseif kind == "match_arm" then
			if not is_field(parent, "value", node) then
				return false
			end
		elseif
			kind ~= "else_clause"
			and kind ~= "match_block"
			and kind ~= "match_expression"
			and kind ~= "parenthesized_expression"
			and kind ~= "unsafe_block"
		then
			return false
		elseif kind == "match_expression" and not is_field(parent, "body", node) then
			return false
		end
		node = parent
	end
	return false
end

vim.treesitter.query.add_predicate("rust-return-position?", function(match, _, _, predicate)
	local captures = match[predicate[2]]
	return captures and is_returned(captures[1])
end)

return true

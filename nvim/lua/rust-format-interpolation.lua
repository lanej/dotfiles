-- luacheck: globals vim
-- Rust format strings have no dedicated Tree-sitter interpolation nodes:
-- macro_invocation > token_tree > string_literal > string_content.
-- Refine only the format argument of recognized formatting macros.
-- Do not recolor strings, JSON-like text, escaped braces, or other macros.
local M = {}
local api = vim.api
local namespace = api.nvim_create_namespace("dotfiles.rust-format-interpolation")
local states = {}
local query

-- The format literal is the first argument, except for writers, which
-- receive a destination before the format. No name-based matching outside
-- an actual Tree-sitter macro_invocation is permitted.
local format_argument = {
	format = 1,
	format_args = 1,
	format_args_nl = 1,
	print = 1,
	println = 1,
	eprint = 1,
	eprintln = 1,
	panic = 1,
	write = 2,
	writeln = 2,
}

local styles = {
	interpolation = { group = "DotfilesSyntaxInterpolation", role = "syntax.interpolation" },
	reference = { group = "@variable.reference", role = "syntax.variable.reference" },
	position = { group = "Number", role = "syntax.number" },
}

-- Returns byte-exact, zero-based, exclusive source ranges. Escaped {{ and }}
-- are ordinary string text. Format-control text after ':' is distinct from
-- both the captured name and the surrounding literal.
function M.tokenize(source)
	local tokens = {}
	local function add(kind, first, last)
		if first < last then
			tokens[#tokens + 1] = {
				kind = kind,
				role = styles[kind].role,
				start_byte = first,
				end_byte = last,
				text = source:sub(first + 1, last),
			}
		end
	end
	local i = 1
	while i <= #source do
		local char = source:sub(i, i)
		local following = source:sub(i + 1, i + 1)
		if (char == "{" and following == "{") or (char == "}" and following == "}") then
			i = i + 2
		elseif char == "{" then
			local closing = source:find("}", i + 1, true)
			if not closing then
				i = i + 1
			else
				local body = source:sub(i + 1, closing - 1)
				local colon = body:find(":", 1, true)
				local argument = colon and body:sub(1, colon - 1) or body
				local named = argument:match("^[%a_][%w_]*$") ~= nil
				local numbered = argument:match("^%d+$") ~= nil
				if argument == "" or named or numbered then
					add("interpolation", i - 1, i)
					if named then
						add("reference", i, i + #argument)
					elseif numbered then
						add("position", i, i + #argument)
					end
					if colon then
						add("interpolation", i + colon - 1, closing - 1)
					end
					add("interpolation", closing - 1, closing)
					i = closing + 1
				else
					i = i + 1
				end
			end
		else
			i = i + 1
		end
	end
	return tokens
end

local function coordinate(content, row, column, offset)
	for i = 1, offset do
		if content:byte(i) == 10 then
			row = row + 1
			column = 0
		else
			column = column + 1
		end
	end
	return row, column
end

local function append_format_tokens(buf, macro, result)
	local name_nodes = macro:field("macro")
	local name_node = name_nodes and name_nodes[1]
	if not name_node or name_node:type() ~= "identifier" then
		return
	end
	local name = vim.treesitter.get_node_text(name_node, buf)
	local desired_argument = format_argument[name]
	if not desired_argument then
		return
	end
	local tree
	for child in macro:iter_children() do
		if child:type() == "token_tree" then
			tree = child
			break
		end
	end
	if not tree then
		return
	end
	local argument_number = 1
	for child in tree:iter_children() do
		local kind = child:type()
		if kind == "," then
			argument_number = argument_number + 1
		elseif argument_number == desired_argument
			and (kind == "string_literal" or kind == "raw_string_literal") then
			for fragment in child:iter_children() do
				if fragment:type() == "string_content" then
					local source = vim.treesitter.get_node_text(fragment, buf)
					local row, column = fragment:range()
					for _, token in ipairs(M.tokenize(source)) do
						local start_row, start_col = coordinate(source, row, column, token.start_byte)
						local end_row, end_col = coordinate(source, row, column, token.end_byte)
						result[#result + 1] = {
							row = start_row,
							column = start_col,
							end_row = end_row,
							end_column = end_col,
							kind = token.kind,
							role = token.role,
							text = token.text,
							source = "rust-format-macro",
						}
					end
					break
				end
			end
			return
		end
	end
end

function M.collect(buf)
	if not api.nvim_buf_is_valid(buf) or vim.bo[buf].filetype ~= "rust" then
		return {}
	end
	local parser = vim.treesitter.get_parser(buf, "rust")
	local trees = parser:parse()
	if not trees or not trees[1] then
		return {}
	end
	query = query or vim.treesitter.query.parse("rust", "(macro_invocation) @macro")
	local tokens = {}
	for _, macro in query:iter_captures(trees[1]:root(), buf, 0, -1) do
		append_format_tokens(buf, macro, tokens)
	end
	return tokens
end

function M.refresh(buf)
	if not api.nvim_buf_is_valid(buf) or not api.nvim_buf_is_loaded(buf) then
		return
	end
	api.nvim_buf_clear_namespace(buf, namespace, 0, -1)
	local state = states[buf]
	if not state then
		return
	end
	local ok, tokens = pcall(M.collect, buf)
	if not ok then
		state.tokens = {}
		-- Missing parsers or query changes must be observable, not silently
		-- interpreted as an intentionally uncolored format string.
		vim.b[buf].dotfiles_rust_format_interpolation_ready = nil
		vim.b[buf].dotfiles_rust_format_interpolation_error = tostring(tokens)
		vim.schedule(function()
			if api.nvim_buf_is_valid(buf) then
				vim.notify_once("Rust format interpolation: " .. tostring(tokens), vim.log.levels.WARN)
			end
		end)
		return
	end
	vim.b[buf].dotfiles_rust_format_interpolation_error = nil
	state.tokens = tokens
	for _, token in ipairs(tokens) do
		api.nvim_buf_set_extmark(buf, namespace, token.row, token.column, {
			end_row = token.end_row,
			end_col = token.end_column,
			hl_group = styles[token.kind].group,
			priority = 135, -- Above LSP semantics (125), below diagnostics.
		})
	end
	vim.b[buf].dotfiles_rust_format_interpolation_ready = api.nvim_buf_get_changedtick(buf)
end

function M.tokens(buf)
	return states[buf] and states[buf].tokens or {}
end

function M.attach(buf)
	if states[buf] then
		M.refresh(buf)
		return
	end
	local state = { tokens = {}, serial = 0 }
	states[buf] = state
	local attached = api.nvim_buf_attach(buf, false, {
		on_lines = function()
			state.serial = state.serial + 1
			local serial = state.serial
			api.nvim_buf_clear_namespace(buf, namespace, 0, -1)
			vim.b[buf].dotfiles_rust_format_interpolation_ready = nil
			vim.defer_fn(function()
				if states[buf] == state and state.serial == serial and api.nvim_buf_is_loaded(buf) then
					M.refresh(buf)
				end
			end, 40)
		end,
		on_reload = function()
			vim.schedule(function()
				if states[buf] == state then
					M.refresh(buf)
				end
			end)
		end,
		on_detach = function()
			states[buf] = nil
		end,
	})
	if not attached then
		states[buf] = nil
		return
	end
	M.refresh(buf)
end

return M

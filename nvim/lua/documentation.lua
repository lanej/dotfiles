-- Grammar nodes define the boundaries. All offsets below are byte offsets.
local M = {}
local api = vim.api
local ns = api.nvim_create_namespace("dotfiles.documentation")
local queries = {}
local patterns = {
	python = "(expression_statement (string) @doc)",
	rust = "[(line_comment) (block_comment)] @doc",
}
for _, lang in ipairs({ "go", "ruby", "lua", "bash", "zsh", "javascript", "typescript", "tsx", "c", "cpp" }) do
	patterns[lang] = "(comment) @doc"
end

local declarations = {
	go = {
		"package_clause",
		"type_declaration",
		"var_declaration",
		"const_declaration",
		"function_declaration",
		"method_declaration",
	},
	ruby = { "method", "singleton_method", "module", "class" },
	bash = { "function_definition" },
	zsh = { "function_definition" },
}

local function attached(node, kinds, cache)
	local key = node:id()
	if cache[key] ~= nil then
		return cache[key]
	end
	local chain = { key }
	local result = false
	local next_node = node:next_named_sibling()
	while next_node and next_node:start() == node:end_() + 1 do
		if next_node:type() ~= "comment" then
			result = vim.tbl_contains(kinds, next_node:type())
			break
		end
		table.insert(chain, next_node:id())
		node, next_node = next_node, next_node:next_named_sibling()
	end
	for _, id in ipairs(chain) do
		cache[id] = result
	end
	return result
end

local function documented(lang, node, line, cache)
	if lang == "python" then
		local stmt = node:parent()
		local parent = stmt:parent()
		if
			parent:type() ~= "module"
			and not (
				parent:type() == "block"
				and vim.tbl_contains({ "function_definition", "class_definition" }, parent:parent():type())
			)
		then
			return false
		end
		local prev = stmt:prev_named_sibling()
		while prev and prev:type() == "comment" do
			prev = prev:prev_named_sibling()
		end
		return not prev and line:match([=[^[rRuU]?["']]=])
	elseif lang == "lua" then
		return line:match("^%-%-%-") or line:match("^%-%-%s*@")
	elseif lang == "rust" then
		return node:field("doc")[1] or line:match("^///[^/]") or line:match("^//!")
	elseif declarations[lang] then
		return not line:match("^#!") and (line:match("^##%s") or attached(node, declarations[lang], cache))
	end
	return line:match("^/%*%*[^*]") or line == "/**" or line:match("^/%*!") or line:match("^///") or line:match("^//!")
end

local headings = {
	Args = true,
	Arguments = true,
	Parameters = true,
	Returns = true,
	Raises = true,
	Examples = true,
	Errors = true,
	Usage = true,
}
-- Only parse explicitly introduced examples. Bound the cache so
-- scrolling through generated API docs cannot retain arbitrary source text.
local examples, count = {}, 0
local function example(lang, source)
	local key = lang .. "\0" .. source
	if examples[key] then
		return examples[key]
	end
	local spans = {}
	local lines = vim.split(source, "\n", { plain = true })
	local query = vim.treesitter.query.get(lang, "highlights")
	if query then
		local parser = vim.treesitter.get_string_parser(source, lang, { injections = { [lang] = "" } })
		local tree = parser:parse()[1]
		for id, node in query:iter_captures(tree:root(), source) do
			local name = query.captures[id]
			local sr, a, er, b = node:range()
			if not name:match("^_") and name ~= "spell" and name ~= "nospell" then
				for row = sr, math.min(er, #lines - 1) do
					local left = row == sr and a or 0
					local right = row == er and b or #lines[row + 1]
					if right > left then
						spans[row] = spans[row] or {}
						table.insert(spans[row], { left, right, "@" .. name .. "." .. lang })
					end
				end
			end
		end
	end
	if count >= 128 then
		examples, count = {}, 0
	end
	examples[key], count = spans, count + 1
	return spans
end

-- A redraw may begin halfway through a YARD example. Recover the surrounding
-- comment run once, keeping indentation and blank lines for the Ruby parser.
local function yard_examples(node, buf, rows)
	local first = node:start()
	if rows[first] ~= nil then
		return
	end
	local prev = node:prev_named_sibling()
	while prev and prev:type() == "comment" and prev:end_() == first - 1 do
		node, first = prev, prev:start()
		prev = node:prev_named_sibling()
	end
	local header, indent, lines, has_code
	local function flush()
		if has_code and #lines <= 128 then
			rows[header] = true
			local source = table.concat(lines, "\n")
			if #source <= 8192 then
				local spans = example("ruby", source)
				for i in ipairs(lines) do
					rows[header + i] = spans[i - 1] or {}
				end
			end
		end
		lines, has_code = nil, false
	end
	while node and node:type() == "comment" and node:start() == first do
		local text = vim.treesitter.get_node_text(node, buf):match("^#+(.*)$") or ""
		local spaces = #text:match("^%s*")
		rows[first] = false
		if lines and (spaces == #text or spaces > indent) then
			has_code = has_code or spaces < #text
			if #lines <= 128 then
				table.insert(lines, text)
			end
		else
			flush()
			if text:match("^%s*@example%s") or text:match("^%s*@example$") then
				header, indent, lines = first, spaces, {}
			end
		end
		first, node = first + 1, node:next_named_sibling()
	end
	flush()
end

local function decorate(text, lang, emit)
	local function capture(pattern, role)
		if pattern:sub(1, 1) == "^" then
			local a, b = text:match(pattern)
			if a then
				emit(a - 1, b - 1, role)
			end
			return
		end
		for a, b in text:gmatch(pattern) do
			emit(a - 1, b - 1, role)
		end
	end
	local code = text:match("^@example%s+()") or (lang == "python" and text:match("^>>>%s+()"))
	if code and code <= #text and #text < 512 then
		emit(0, code - 2, "tag")
		for _, token in ipairs(example(lang, text:sub(code))[0] or {}) do
			emit(code - 1 + token[1], code - 1 + token[2], token[3])
		end
		return
	end
	local heading = text:match("^(%a+):?%s*$")
	if text:match("^#+%s") or headings[heading] then
		emit(0, #text, "heading")
	end
	capture("`()[^`]+()`", "reference")
	if lang == "go" then
		capture("%[()[%w_.:]+()%]", "reference")
	end
	if lang == "ruby" then
		capture("^@param%s+[%w_]+%s+%[()[^%]]+()%]", "type")
	end
	capture("^()[@\\:]%a+()", "tag")
	capture("{@()link()%s", "tag")
	capture("{@link%s+()[%w_.:#]+()", "reference")
	capture("^[@\\]%a+%s+{()[^}]+()}", "type")
	capture("^[@\\]%a+%s+%[()[^%]]+()%]", "type")
	capture("^:type%s+[%w_]+:%s*()[%w_.]+()", "type")
	if text:match("^[@\\:]param%s") then
		capture("^[@\\:]param%s+()[%w_]+()", "parameter")
		capture("^@param%s+%b{}%s+%[?()[%w_]+()", "parameter")
		if lang == "lua" then
			capture("^@param%s+[%w_]+%s+()[%w_.]+()", "type")
		end
	elseif lang == "python" then
		capture("^()[%w_]+()%s+%b():", "parameter")
		capture("^[%w_]+%s+%(()[^)]+()%):", "type")
		capture("^()[%w_]+()%s+:%s+", "parameter")
		capture("^[%w_]+%s+:%s+()[%w_.]+()", "type")
	elseif lang == "lua" then
		capture("^@return%s+()[%w_.]+()", "type")
	end
	capture("^```()[%w_]+()", "example")
end

local function draw(_, _, buf, first, _, last, col)
	local active = vim.treesitter.highlighter.active[buf]
	if not active then
		return
	end
	local parser = active.tree
	local lang = parser:lang()
	if not patterns[lang] then
		return
	end
	queries[lang] = queries[lang] or vim.treesitter.query.parse(lang, patterns[lang])
	local cache, yard = {}, {}
	local stop = last + (col > 0 and 1 or 0)
	for _, tree in pairs(parser:trees()) do
		for _, node in queries[lang]:iter_captures(tree:root(), buf, first, stop) do
			local sr, sc, er, ec = node:range()
			local start = api.nvim_buf_get_lines(buf, sr, sr + 1, false)[1] or ""
			if documented(lang, node, start:sub(sc + 1), cache) then
				for row = math.max(sr, first), math.min(er, stop - 1) do
					local offset = row == sr and sc or 0
					local line = (api.nvim_buf_get_lines(buf, row, row + 1, false)[1] or ""):sub(
						offset + 1,
						row == er and ec or -1
					)
					local prefix = lang == "python"
							and (row == sr and line:match([[^[rRuU]?["']+%s*]]) or line:match("^%s*"))
						or line:match("^%s*[/!*%-#]+%s*")
						or ""
					local body = line:sub(#prefix + 1)
					if lang == "python" and row == er then
						body = body:gsub([=[["']+$]=], "")
					end
					if lang ~= "python" then
						body = body:gsub("%*/$", "")
					end
					local function mark(a, b, role, priority)
						if b <= a then
							return
						end
						api.nvim_buf_set_extmark(buf, ns, row, offset + a, {
							end_col = offset + b,
							ephemeral = true,
							priority = priority,
							hl_group = role:sub(1, 1) == "@" and role or "@comment." .. role,
						})
					end
					mark(0, #prefix, "delimiter", 130)
					mark(#prefix + #body, #line, "delimiter", 130)
					if lang ~= "rust" then
						mark(#prefix, #prefix + #body, "prose", 115)
					end
					if lang == "ruby" then
						yard_examples(node, buf, yard)
					end
					if yard[row] == true then
						-- A YARD block can have a prose title after the tag.
						mark(#prefix, #prefix + #"@example", "tag", 135)
					elseif yard[row] then
						local base = #line:match("^#+")
						for _, token in ipairs(yard[row]) do
							mark(base + token[1], base + token[2], token[3], 135)
						end
					else
						decorate(body, lang, function(a, b, role)
							mark(#prefix + a, #prefix + b, role, 135)
						end)
					end
				end
			end
		end
	end
end

function M.setup()
	api.nvim_set_decoration_provider(ns, { on_range = draw })
end

return M

-- Refine command words in Vim syntax with shfmt's parser. Tree-sitter provides
-- its own command captures when active. No shell is invoked to read a buffer.
local M = {}
local api = vim.api
local ns = api.nvim_create_namespace("dotfiles.shell-command-position")
local buffers = {}
local fenced = { markdownHighlight_sh = "bash", markdownHighlight_zsh = "zsh" }
local max_source = 64 * 1024 -- shfmt's JSON contains byte positions for every AST field.

local function language(buf)
	if vim.treesitter.highlighter.active[buf] or not vim.b[buf].current_syntax then
		return nil
	end
	local ft = vim.bo[buf].filetype
	if vim.bo[buf].syntax ~= ft then
		return nil
	end
	if ft == "sh" and vim.b[buf].is_bash ~= nil then
		return "bash"
	end
	if ft == "zsh" or ft == "markdown" then
		return ft
	end
end

-- Only inspect lines that could be fence delimiters. The installed Markdown
-- syntax decides which marker actually opens or closes a shell fence.
local function sections(buf, lang)
	local count = api.nvim_buf_line_count(buf)
	if lang ~= "markdown" then
		return { { first = 0, last = count, lang = lang } }
	end
	local parts, open = {}, nil
	api.nvim_buf_call(buf, function()
		for row, line in ipairs(api.nvim_buf_get_lines(buf, 0, -1, false)) do
			local col = line:find("[^	 ]")
			if col and (line:sub(col, col + 2) == "```" or line:sub(col, col + 2) == "~~~") then
				local stack = vim.fn.synstack(row, col)
				if vim.fn.synIDattr(stack[#stack] or 0, "name") == "markdownCodeDelimiter" then
					if open then
						open.last = row - 1
						open = nil
					else
						for _, id in ipairs(stack) do
							local shell = fenced[vim.fn.synIDattr(id, "name")]
							if shell then
								open = { first = row, last = count, lang = shell }
								table.insert(parts, open)
								break
							end
						end
					end
				end
			end
		end
	end)
	return parts
end

-- Executed in a libuv worker. The verbose syntax tree stays off the UI thread;
-- only literal command names and their byte coordinates are returned.
local function command_spans(json)
	local decoded, tree = pcall(vim.json.decode, json)
	local spans = {}
	local pending = decoded and type(tree) == "table" and { tree } or {}
	while #pending > 0 do
		local node = table.remove(pending)
		local word = node.Type == "CallExpr" and node.Args and node.Args[1]
		local part = word and word.Parts and word.Parts[1]
		if
			part
			and not word.Parts[2]
			and part.Type == "Lit"
			and part.Pos.Line == part.End.Line
			and part.Value:match("^[%w_.%-\128-\255]+$")
		then
			table.insert(spans, { part.Pos.Line, part.Pos.Col, part.End.Col, part.Value })
		end
		for _, child in pairs(node) do
			if type(child) == "table" and child.Offset == nil and child.Line == nil then
				table.insert(pending, child)
			end
		end
	end
	table.sort(spans, function(a, b)
		if a[1] == b[1] then
			return a[2] < b[2]
		end
		return a[1] < b[1]
	end)
	return vim.mpack.encode(spans)
end

-- sh.vim uses these container groups for unclassified text inside commands.
local inherited = { shCommandSub = true, shCommandSubBQ = true, shParen = true }

local function mark(buf, first, lines, span)
	local line, col, finish, value = unpack(span)
	-- shfmt uses one-based byte columns and an exclusive end. Preserve escape
	-- and quote styling if the literal differs from the actual source word.
	if not lines[line] or lines[line]:sub(col, finish - 1) ~= value then
		return
	end
	local row = first + line
	local role = "DotfilesSyntaxExit"
	if value ~= "return" then
		local group = vim.fn.synID(row, col, 1)
		if
			group ~= 0
			and not inherited[vim.fn.synIDattr(group, "name")]
			and next(api.nvim_get_hl(0, { id = group, link = true }))
		then
			return
		end
		role = "Function"
	end
	api.nvim_buf_set_extmark(buf, ns, row - 1, col - 1, { end_col = finish - 1, hl_group = role })
end

local function highlight(buf, section, lines, json, current, done)
	local function apply(packed)
		if not current() then
			return
		end
		local spans = vim.mpack.decode(packed)
		local i = 1
		local function batch()
			if not current() then
				return
			end
			local deadline = vim.uv.hrtime() + 4000000
			api.nvim_buf_call(buf, function()
				while i <= #spans do
					mark(buf, section.first, lines, spans[i])
					i = i + 1
					if vim.uv.hrtime() >= deadline then
						break
					end
				end
			end)
			if i <= #spans then
				vim.defer_fn(batch, 1)
			else
				done()
			end
		end
		batch()
	end
	vim.uv.new_work(command_spans, vim.schedule_wrap(apply)):queue(json)
end

local function parse(buf, state, serial)
	local tick = api.nvim_buf_get_changedtick(buf)
	local lang = language(buf)
	local function current()
		return buffers[buf] == state
			and state.serial == serial
			and api.nvim_buf_is_loaded(buf)
			and api.nvim_buf_get_changedtick(buf) == tick
			and language(buf) == lang
	end
	local parts = lang and vim.fn.executable("shfmt") == 1 and sections(buf, lang) or {}
	local i = 0
	local function advance()
		if not current() then
			return
		end
		while i < #parts do
			i = i + 1
			local part = parts[i]
			local bytes = api.nvim_buf_get_offset(buf, part.last) - api.nvim_buf_get_offset(buf, part.first)
			if bytes > 0 and bytes <= max_source then
				local lines = api.nvim_buf_get_lines(buf, part.first, part.last, false)
				local function complete(result)
					if not current() then
						return
					end
					state.job = nil
					if result.code == 0 and result.stdout and #result.stdout <= 8 * 1024 * 1024 then
						highlight(buf, part, lines, result.stdout, current, advance)
					else
						advance()
					end
				end
				local ok, job = pcall(
					vim.system,
					{ "shfmt", "-ln=" .. part.lang, "-to-json" },
					{ stdin = table.concat(lines, "\n") .. "\n", timeout = 3000 },
					vim.schedule_wrap(complete)
				)
				if ok then
					state.job = job
					return
				end
			end
		end
		vim.b[buf].dotfiles_shell_commands_ready = tick
	end
	advance()
end

local function refresh(buf, state)
	state.serial = state.serial + 1
	local serial = state.serial
	state.timer:stop()
	if state.job then
		state.job:kill(15)
		state.job = nil
	end
	api.nvim_buf_clear_namespace(buf, ns, 0, -1)
	vim.b[buf].dotfiles_shell_commands_ready = nil
	state.timer:start(
		80,
		0,
		vim.schedule_wrap(function()
			if buffers[buf] == state and state.serial == serial and api.nvim_buf_is_loaded(buf) then
				parse(buf, state, serial)
			end
		end)
	)
end

function M.attach()
	local buf = api.nvim_get_current_buf()
	if not buffers[buf] then
		local state = { timer = assert(vim.uv.new_timer()), serial = 0 }
		buffers[buf] = state
		api.nvim_buf_attach(buf, false, {
			on_lines = function()
				refresh(buf, state)
			end,
			on_reload = function()
				refresh(buf, state)
			end,
			on_detach = function()
				buffers[buf] = nil
				state.timer:close()
				if state.job then
					state.job:kill(15)
				end
			end,
		})
	end
	refresh(buf, buffers[buf])
end

-- Tree-sitter clears 'syntax' on startup. A manual filetype/syntax change
-- must also remove marks left by the preceding highlighter.
local group = api.nvim_create_augroup("dotfiles_shell_command_position", { clear = true })
api.nvim_create_autocmd({ "Syntax", "FileType" }, {
	group = group,
	callback = function(ev)
		if buffers[ev.buf] then
			refresh(ev.buf, buffers[ev.buf])
		end
	end,
})
api.nvim_create_autocmd("SourcePost", {
	group = group,
	pattern = "*/syntax/nosyntax.vim",
	callback = function()
		for buf, state in pairs(buffers) do
			refresh(buf, state)
		end
	end,
})
return M

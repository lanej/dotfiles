local M = {}
local context = require("navigation-context")
local native = require("fzf-lua.previewer.builtin").buffer_or_file

local function file_count(n, more)
	return n .. (more and " more " or " ") .. (n == 1 and "file" or "files")
end

local function stats(result)
	if result.code ~= 0 then
		return { { "unavailable", "DiagnosticWarn" } }
	end
	local files, added, removed = 0, 0, 0
	for _, counts in pairs(context.numstat(result.stdout)) do
		files = files + 1
		if counts then
			added, removed = added + counts[1], removed + counts[2]
		end
	end
	if files == 0 then
		return
	end
	local deletions = string.format("%8s", removed > 0 and "-" .. removed or ""):gsub("-", "−")
	return {
		{ string.format("%10s", file_count(files)), "Comment" },
		{ string.format("%8s", added > 0 and "+" .. added or ""), "GitSignsAdd" },
		{ deletions, "GitSignsDelete" },
	}
end

local labels = {
	staged = { "Staged", "GitSignsAdd" },
	modified = { "Unstaged", "GitSignsChange" },
	partial = { "Partial", "Special" },
	untracked = { "Untracked", "Constant" },
	conflicts = { "Conflict", "DiagnosticError" },
}

local function render(tree, primary, opts, results, win)
	local width, height = vim.api.nvim_win_get_width(win), vim.api.nvim_win_get_height(win)
	local title = opts.branch_icon .. " " .. tree.label
	local path = vim.fn.fnamemodify(tree.path, ":~"):gsub("%c", " ")
	local lines = { { "  ", { context.clip(path, width - 4, true), "Comment" } } }
	local compact = height < 16
	local function heading(label)
		if not compact then
			table.insert(lines, "")
		end
		table.insert(lines, { { "  " .. label, "Title" } })
	end

	local function change(label, result)
		local totals = stats(result)
		if not totals then
			return
		end
		if #lines == 1 then
			heading("Changes")
		end
		local column = math.max(11, math.min(width - 32, 28))
		local name = context.clip(label[1], column - 1)
		local padding = column - vim.fn.strdisplaywidth(name)
		table.insert(lines, vim.list_extend({ "    ", { name, label[2] }, string.rep(" ", padding) }, totals))
	end
	change(labels.staged, results.staged)
	change(labels.modified, results.unstaged)
	if results.branch then
		change({ "Committed vs " .. (primary.branch or primary.head:sub(1, 7)), "Function" }, results.branch)
	end

	local commits = {}
	for line in (results.log.stdout or ""):gmatch("[^\n]+") do
		local hash, timestamp, subject = line:match("^(%x+)\t(%d+)\t(.*)$")
		if hash then
			table.insert(commits, {
				"    ",
				{ hash, "Function" },
				"  ",
				{ string.format("%4s", opts.age(tonumber(timestamp), os.time())), "Comment" },
				"  ",
				context.clip(subject:gsub("%c", " "), width - #hash - 14),
			})
		end
	end
	local pending = results.status.code == 0 and opts.changes(results.status.stdout, 8)
	if not pending then
		heading("Git status unavailable")
	elseif pending.total > 0 then
		heading("Local files")
		-- Leave the latest commits visible even when most files are dirty.
		local limit = height - #lines
		if #commits > 0 then
			limit = limit - (compact and 1 + math.min(#commits, 2) or 2 + #commits)
		end
		if pending.total > limit then
			limit = limit - 1 -- reserve the overflow count
		end
		local shown = math.min(#pending.files, math.max(1, limit))
		for i = 1, shown do
			local file = pending.files[i]
			local label, hl = unpack(labels[file.kind])
			table.insert(lines, {
				"    ",
				{ string.format("%-11s", label), hl },
				context.clip(file.path, width - 17, true),
			})
		end
		if pending.total > shown then
			table.insert(lines, { { "    … " .. file_count(pending.total - shown, true), "Comment" } })
		end
	end
	if #commits > 0 then
		heading("Recent commits")
		vim.list_extend(lines, commits)
	elseif results.log.code ~= 0 then
		heading("Commit history unavailable")
	end
	return {
		path = tree.path,
		title = " " .. context.clip(title, width - 4) .. " ",
		content = lines,
		do_not_cache = true,
	}
end

function M.new(opts)
	local previewer = native:extend()
	function previewer:close(keep)
		if self.pending then
			opts.cancel(self.pending)
		end
		native.close(self, keep)
	end
	function previewer:parse_entry(entry, done)
		if self.pending then
			opts.cancel(self.pending)
		end
		local tree, primary = opts.resolve(entry)
		if not tree or tree.prunable or not vim.uv.fs_stat(tree.path) then
			return { content = { "Worktree unavailable" } }
		end
		local function diff(arg)
			return { "diff", "--no-ext-diff", "--no-textconv", "--numstat", "-z", arg }
		end
		local commands = {
			status = opts.status_args,
			log = { "log", "-6", "--no-color", "--no-show-signature", "--format=%h%x09%ct%x09%s" },
			staged = diff("--cached"),
			unstaged = diff(),
		}
		if tree ~= primary then
			commands.branch = diff(primary.head .. "...HEAD")
		end
		local run, results, remaining = { jobs = {} }, {}, vim.tbl_count(commands)
		self.pending = run
		for key, args in pairs(commands) do
			opts.git(tree.path, args, function(result)
				results[key] = result
				remaining = remaining - 1
				if remaining == 0 and self.win:validate_preview() then
					done(render(tree, primary, opts, results, self.win.preview_winid))
				end
			end, run)
		end
	end
	return previewer
end

return M

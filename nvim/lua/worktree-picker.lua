local M = {}

local function display(text)
	return text:gsub("[%c]", " ")
end

local function column(text, width)
	text = display(text)
	if vim.fn.strdisplaywidth(text) > width then
		local prefix = vim.fn.strcharpart(text, 0, math.floor(width / 3))
		local suffix = vim.fn.strcharpart(text, vim.fn.strchars(text) - (width - vim.fn.strchars(prefix) - 1))
		text = prefix .. "…" .. suffix
		while vim.fn.strdisplaywidth(text) > width do
			suffix = vim.fn.strcharpart(suffix, 1)
			text = prefix .. "…" .. suffix
		end
	end
	return text .. string.rep(" ", width - vim.fn.strdisplaywidth(text))
end

local function age(timestamp, now)
	if not timestamp then
		return "?"
	end
	local seconds = math.max(0, now - timestamp)
	if seconds < 60 then
		return "now"
	elseif seconds < 3600 then
		return math.floor(seconds / 60) .. "m"
	elseif seconds < 86400 then
		return math.floor(seconds / 3600) .. "h"
	elseif seconds < 86400 * 365 then
		return math.floor(seconds / 86400) .. "d"
	end
	return math.floor(seconds / (86400 * 365)) .. "y"
end

local function parse_worktrees(output)
	local trees, tree = {}, nil
	for _, field in ipairs(vim.split(output, "\0", { plain = true })) do
		local key, value = field:match("^(%S+)%s(.*)$")
		if key == "worktree" then
			tree = { path = value }
			table.insert(trees, tree)
		elseif tree then
			if key == "HEAD" then
				tree.head = value
			elseif key == "branch" then
				tree.branch = value:gsub("^refs/heads/", "")
			elseif key == "locked" or field == "locked" then
				tree.locked = true
			elseif key == "prunable" or field == "prunable" then
				tree.prunable = true
			elseif field == "bare" then
				tree.bare = true
			end
		end
	end
	return trees
end

local function location(path, primary)
	if path == primary.path then
		return primary.reference and "reference" or "primary"
	elseif path:sub(1, #primary.path + 12) == primary.path .. "/.worktrees/" then
		return "local/" .. path:sub(#primary.path + 13)
	end
	local codex = path:match("/codex%-worktrees/([^/]+)/[^/]+$")
	if codex then
		return "codex/" .. codex
	end
	local home = vim.env.HOME
	if home and path:sub(1, #home + 1) == home .. "/" then
		return "~/" .. path:sub(#home + 2)
	end
	return path
end

local status_args = { "status", "--porcelain=v1", "-z", "--untracked-files=all" }

local function changes(output, limit)
	local counts = { staged = 0, modified = 0, untracked = 0, conflicts = 0, total = 0, files = {} }
	local records = vim.split(output, "\0", { plain = true, trimempty = true })
	local i = 1
	while i <= #records do
		local status = records[i]:sub(1, 2)
		local kind
		if status == "??" then
			kind = "untracked"
		elseif status:find("U") or status == "AA" or status == "DD" then
			kind = "conflicts"
		elseif status:sub(1, 1) == " " then
			kind = "modified"
		elseif status:sub(2) == " " then
			kind = "staged"
		else
			kind = "partial"
		end
		if kind == "partial" then
			counts.staged = counts.staged + 1
			counts.modified = counts.modified + 1
		else
			counts[kind] = counts[kind] + 1
		end
		-- With -z a rename/copy consumes a second record containing its old path.
		local renamed = status:find("[RC]")
		counts.total = counts.total + 1
		if limit and #counts.files < limit then
			local path = records[i]:sub(4)
			if renamed then
				path = records[i + 1] .. " → " .. path
			end
			table.insert(counts.files, { kind = kind, path = display(path) })
		end
		i = i + (renamed and 2 or 1)
	end
	return counts
end

local function summary(tree, icon)
	if tree.prunable or not vim.uv.fs_stat(tree.path) then
		return "missing"
	elseif tree.status_error then
		return "status ?"
	elseif not tree.changes then
		return "loading"
	end
	local parts = {}
	for _, direction in ipairs({ "ahead", "behind" }) do
		if tree[direction] ~= 0 then
			table.insert(parts, icon(direction, tree[direction] or "?"))
		end
	end
	local counts = tree.changes
	if counts.staged > 0 then
		table.insert(parts, icon("staged", counts.staged))
	end
	if counts.modified > 0 then
		table.insert(parts, icon("M", counts.modified))
	end
	if counts.untracked > 0 then
		table.insert(parts, icon("?", counts.untracked))
	end
	if counts.conflicts > 0 then
		table.insert(parts, icon("U", counts.conflicts))
	end
	return #parts > 0 and table.concat(parts, " ") or icon("clean")
end

-- fzf-lua resolves the direction and usable area on each resize or rotation.
-- Size this picker from the complete Git snapshot, never the filtered matches.
local function fit_preview(win, count, widest)
	local normalize = win.normalize_preview_layout
	local buffer = win.fzf_bufnr
	function win:normalize_preview_layout()
		local layout = normalize(self)
		-- fzf-lua can reuse this window for a different picker's terminal.
		if self.fzf_bufnr ~= buffer then
			self.normalize_preview_layout = normalize
			return layout
		end
		local stacked = layout.pos == "down" or layout.pos == "up"
		local space = stacked and self.winopts.height or self.winopts.width
		if space < 6 then
			return layout
		end
		-- Keep a short list and its preview centered together on large displays.
		if not self.fullscreen then
			local opts = self.winopts
			local height = math.min(opts.height, 24 + (stacked and count + 1 or 0))
			local width = math.min(opts.width, 120 + (stacked and 0 or widest + 4))
			opts.row = opts.row + math.floor((opts.height - height) / 2)
			opts.col = opts.col + math.floor((opts.width - width) / 2)
			opts.height, opts.width = height, width
			space = stacked and height or width
		end
		if stacked then
			-- Keep the query and three results usable on shorter screens.
			local minimum = math.min(18, space - 4)
			layout.size = math.max(minimum, space - count - 1)
		else
			-- Leave room for fzf's pointer, selection marker, spacing and scrollbar.
			local minimum = math.min(80, math.floor(space / 2))
			layout.size = math.max(minimum, space - widest - 4)
		end
		layout.str = layout.pos .. ":" .. layout.size
		return layout
	end
	if win:validate() then
		win:redraw()
	end
end

function M.pick()
	local active = { jobs = {}, closed = false }
	local function cancel(run)
		run.closed = true
		if run.finish then
			run.finish()
			run.finish = nil
		end
		if run.autocmd then
			pcall(vim.api.nvim_del_autocmd, run.autocmd)
			run.autocmd = nil
		end
		for _, job in ipairs(run.jobs) do
			if not job:is_closing() then
				job:kill(15)
			end
		end
	end
	local function git(path, args, callback, owner)
		local run = owner or active
		local command = vim.list_extend({ "git", "--no-optional-locks", "-C", path }, args)
		local ok, job = pcall(
			vim.system,
			command,
			{ timeout = 5000 },
			vim.schedule_wrap(function(result)
				if not run.closed then
					callback(result)
				end
			end)
		)
		if ok then
			table.insert(run.jobs, job)
		else
			callback({ code = 1, stdout = "", stderr = tostring(job) })
		end
	end
	local list_args = { "worktree", "list", "--porcelain", "-z" }
	local function worktrees(result)
		if result.code ~= 0 then
			vim.notify("Cannot list worktrees: " .. result.stderr, vim.log.levels.ERROR)
			return
		end
		local trees = parse_worktrees(result.stdout)
		local bare = trees[1] and trees[1].bare
		trees = vim.tbl_filter(function(tree)
			return not tree.bare
		end, trees)
		local primary = trees[1]
		if not primary or not primary.head then
			vim.notify("No working checkouts found", vim.log.levels.WARN)
			return
		end
		primary.reference = bare
		return trees
	end
	git(vim.fn.getcwd(), { "rev-parse", "--show-toplevel" }, function(root)
		if root.code ~= 0 then
			vim.notify("Not in a git repository", vim.log.levels.ERROR)
			return
		end
		local current = root.stdout:gsub("\n$", "")
		git(current, list_args, function(result)
			local initial = worktrees(result)
			if not initial then
				return
			end
			local primary = initial[1]
			local tokens = require("dotfiles-theme").tokens()
			local icon = require("dotfiles-theme").git_icons()
			local current_mark = tokens["symbol.ui.selection"]
			local lock_mark = tokens["symbol.sandbox.enabled"]
			local by_id = {}
			local function resolve(entry)
				local id = entry and entry:match("^(%d+)\t")
				return id and by_id[tonumber(id)], primary
			end
			local branch_width, path_width = 32, 22
			local function row(tree, now)
				return (tree.current and current_mark .. " " or "  ")
					.. column(tree.label, branch_width)
					.. "  "
					.. column(location(tree.path, primary), path_width)
					.. "  "
					.. column(age(tree.activity, now), 4)
					.. "  "
					.. summary(tree, icon)
			end
			local fzf = require("fzf-lua")
			local function populate(trees, run, win)
				if not trees then
					cancel(run)
					return
				end
				local cb = run.finish
				primary = trees[1]
				local cwd, current_tree = vim.uv.fs_realpath(vim.fn.getcwd()), nil
				for _, tree in ipairs(trees) do
					local path = vim.uv.fs_realpath(tree.path)
					if cwd and path and (cwd == path or cwd:sub(1, #path + 1) == path .. "/") then
						if not current_tree or #tree.path > #current_tree.path then
							current_tree = tree
						end
					end
					tree.label = tree.branch or ("detached@" .. (tree.head or ""):sub(1, 7))
					if tree.locked then
						tree.label = tree.label .. " " .. lock_mark
					end
				end
				for _, tree in ipairs(trees) do
					tree.current = tree == current_tree
				end
				local pending, next_tree = #trees, 1
				local function complete()
					pending = pending - 1
					if pending == 0 then
						table.sort(trees, function(a, b)
							if a.current ~= b.current then
								return a.current
							elseif (a.activity or 0) ~= (b.activity or 0) then
								return (a.activity or 0) > (b.activity or 0)
							end
							return a.path < b.path
						end)
						by_id = trees
						local now, widest = os.time(), 0
						for id, tree in ipairs(trees) do
							local label = row(tree, now)
							local plain = fzf.utils.strip_ansi_coloring(label)
							widest = math.max(widest, vim.fn.strdisplaywidth(plain))
							cb(id .. "\t" .. label)
						end
						fit_preview(win, #trees, widest)
						run.finish = nil
						cb()
					end
				end
				local inspect
				inspect = function()
					local tree = trees[next_tree]
					next_tree = next_tree + 1
					if not tree or run.closed then
						return
					end
					if tree.prunable or not vim.uv.fs_stat(tree.path) then
						complete()
						inspect()
						return
					end
					local remaining = 4
					local function done()
						remaining = remaining - 1
						if remaining == 0 then
							complete()
							inspect()
						end
					end
					git(tree.path, status_args, function(status)
						tree.status_error = status.code ~= 0
						tree.changes = status.code == 0 and changes(status.stdout) or nil
						done()
					end)
					git(tree.path, { "log", "-1", "--format=%ct" }, function(commit)
						local timestamp = tonumber(commit.stdout)
						if timestamp then
							tree.activity = math.max(tree.activity or 0, timestamp)
						end
						done()
					end)
					git(tree.path, { "reflog", "-1", "--format=%gD", "--date=unix", "HEAD" }, function(reflog)
						local timestamp = tonumber(reflog.stdout:match("@{(%d+)}"))
						if timestamp then
							tree.activity = math.max(tree.activity or 0, timestamp)
						end
						done()
					end)
					git(tree.path, { "rev-list", "--left-right", "--count", primary.head .. "...HEAD" }, function(diff)
						if diff.code == 0 then
							local behind, ahead = diff.stdout:match("(%d+)%s+(%d+)")
							tree.ahead, tree.behind = tonumber(ahead), tonumber(behind)
						end
						done()
					end)
				end
				-- Bound concurrent inspection to four worktrees; no UI-thread Git waits.
				for _ = 1, math.min(4, #trees) do
					inspect()
				end
			end
			fzf.fzf_exec(function(cb)
				-- fzf-lua reuses this producer on resume. Each opening owns its jobs.
				cancel(active)
				active = { jobs = {}, closed = false }
				local run = active
				local win = fzf.utils.fzf_winobj()
				run.finish = cb
				-- Hiding a picker preserves its terminal and producer. Cancel only
				-- when that terminal exits or is wiped, including during inspection.
				run.autocmd = vim.api.nvim_create_autocmd({ "TermClose", "BufWipeout" }, {
					buffer = win.fzf_bufnr,
					once = true,
					callback = function()
						cancel(run)
					end,
				})
				-- Reuse the first listing for startup only. HEADs, locks and paths can all change before resume.
				if initial then
					populate(initial, run, win)
					initial = nil
				else
					git(primary.path, list_args, function(listing)
						populate(worktrees(listing), run, win)
					end)
				end
			end, {
				prompt = "",
				-- The default hide profile retains stale rows after changing cwd.
				-- Closing on selection lets resume inspect Git and cwd again.
				no_hide = true,
				fzf_colors = {
					true,
					["bg+"] = { "bg", "FzfLuaFzfNormal" },
					["fg+"] = { "fg", "FzfLuaFzfNormal", "regular" },
					["hl+"] = { "fg", "FzfLuaFzfMatch", "regular" },
				},
				fzf_opts = {
					["--ansi"] = true,
					["--delimiter"] = "\t",
					["--with-nth"] = "2..",
					["--no-sort"] = true,
					["--no-separator"] = true,
				},
				winopts = {
					title = " " .. display(vim.fs.basename(primary.path)) .. " · Worktrees ",
					width = 0.94,
					height = 0.85,
					preview = {
						wrap = false,
						winopts = { number = false, relativenumber = false, cursorline = false, signcolumn = "no" },
					},
				},
				previewer = {
					syntax = false,
					_ctor = function()
						return require("worktree-preview").new({
							resolve = resolve,
							status_args = status_args,
							changes = changes,
							branch_icon = tokens["symbol.git.file.branch"],
							git = git,
							cancel = cancel,
							age = age,
						})
					end,
				},
				actions = {
					["default"] = function(selected)
						local tree = resolve(selected and selected[1])
						if not tree then
							return
						end
						if not vim.uv.fs_stat(tree.path) then
							vim.notify("Worktree is missing: " .. tree.path, vim.log.levels.ERROR)
							return
						end
						local switching = not tree.current
						if switching then
							-- WHY: Prosession wipes buffers even when they contain unsaved edits.
							for _, buffer in ipairs(vim.api.nvim_list_bufs()) do
								if vim.bo[buffer].modified then
									vim.notify("Save unsaved buffers before switching worktrees", vim.log.levels.WARN)
									return
								end
							end
						end
						vim.cmd("cd " .. vim.fn.fnameescape(tree.path))
						if switching then
							vim.cmd("ProsessionReset")
						end
						vim.notify("cwd → " .. tree.path)
					end,
				},
			})
		end)
	end)
end

return M

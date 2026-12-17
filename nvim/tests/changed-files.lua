-- Isolated acceptance: uv run --no-project scripts/test-nvim-navigation.py --check changed-files
local checkout = vim.fn.getcwd()
vim.env.PATH = checkout .. "/bin:" .. vim.env.PATH
local plugins = vim.env.NVIM_TEST_PLUGIN_ROOT or vim.fn.expand("~/.local/share/nvim/lazy")
vim.opt.runtimepath:prepend(checkout .. "/nvim")
vim.opt.runtimepath:append(plugins .. "/fzf-lua")
vim.opt.runtimepath:append(plugins .. "/nvim-web-devicons")
vim.opt.runtimepath:append(plugins .. "/gitsigns.nvim")
vim.opt.runtimepath:append(vim.env.NVIM_TEST_SITE or vim.fn.expand("~/.local/share/nvim/site"))
vim.g.mapleader = ","
vim.o.columns = 160
vim.o.lines = 45
vim.o.hidden = true
vim.o.swapfile = false
vim.cmd("syntax on")
require("gitsignsconfig")
require("fzfconfig")
local fzf = require("fzf-lua")
local repo = vim.fn.tempname() .. " with spaces"
vim.fn.mkdir(repo, "p")
repo = assert(vim.uv.fs_realpath(repo))
local function git(...)
	local result = vim.system(vim.list_extend({ "git", "-C", repo }, { ... }), {}):wait()
	assert(result.code == 0, result.stderr)
end
local function write(file, lines)
	vim.fn.writefile(lines, repo .. "/" .. file)
end
local function wait(predicate, message)
	assert(vim.wait(5000, predicate, 10), message .. "\n" .. vim.fn.execute("messages"))
end
local function keys(mapping)
	vim.cmd.normal(vim.api.nvim_replace_termcodes(mapping, true, false, true))
end
local function workflow()
	git("init", "-qb", "main")
	git("config", "user.name", "Fixture")
	git("config", "user.email", "fixture@example.invalid")
	git("config", "commit.gpgsign", "false")
	git("config", "core.hooksPath", "/dev/null")
	local lines = {}
	for i = 1, 12 do
		lines[i] = "local value" .. i .. " = " .. i
	end
	vim.fn.writefile(lines, repo .. "/sample.lua", "b")
	vim.fn.writefile({ "local unchanged = true", "local value = 1" }, repo .. "/no-newline.lua", "b")
	local long_line = "local unchanged = '" .. string.rep("x", 5000) .. "'"
	vim.fn.writefile({ long_line .. "\r", "local value = 1" }, repo .. "/crlf.lua", "b")
	write("source.lua", { "return true" })
	write("deleted.lua", { "return false" })
	git("add", ".")
	git("commit", "-qm", "baseline")
	git("update-ref", "refs/remotes/origin/main", "HEAD")
	-- Exercise the supported origin/main fallback without origin/HEAD.
	lines[2] = "local branch_change = 2"
	vim.fn.writefile(lines, repo .. "/sample.lua", "b")
	write("added.lua", { "local added_file = true", "return added_file" })
	git("add", ".")
	git("commit", "-qm", "branch changes")
	lines[5] = "local staged_change = 5"
	vim.fn.writefile(lines, repo .. "/sample.lua", "b")
	git("add", "sample.lua")
	lines[8] = "local unstaged_change = 8"
	vim.fn.writefile(lines, repo .. "/sample.lua", "b")
	vim.fn.writefile({ "local unchanged = true", "local value = 2" }, repo .. "/no-newline.lua", "b")
	vim.fn.writefile({ long_line .. "\r", "local value = 2" }, repo .. "/crlf.lua", "b")
	write("added.lua", { "local added_file = 'edited again'", "return added_file" })
	git("rm", "-q", "deleted.lua")
	vim.fn.mkdir(repo .. "/nested/one", "p")
	vim.fn.mkdir(repo .. "/nested/two", "p")
	write("nested/one/shared.lua", { "return 1" })
	write("nested/two/shared.lua", { "return 2" })
	write("nested/unique.lua", { "return 3" })
	write("large.lua", vim.split(string.rep("return true\n", 1234), "\n", { trimempty = true }))
	write('new "file".lua', { "local new_file = true", "return new_file" })
	vim.cmd.cd(vim.fn.fnameescape(repo))
	vim.cmd.edit("sample.lua")
	local source = vim.api.nvim_get_current_buf()
	vim.bo.filetype = "lua"
	vim.api.nvim_buf_set_lines(source, 7, 8, false, { "local unsaved_change = 8" })
	local previews = {}
	keys(",cf")
	wait(function()
		return vim.bo.buftype == "terminal"
			and table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), "\n"):find("sample.lua", 1, true)
	end, "Changed-file picker did not open")
	local listing = table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), "\n")
	assert(
		listing:match("sample%.lua[^\n]*%+3 +−3"),
		"Branch, staged and working counts must agree with the preview base"
	)
	assert(listing:match("large%.lua[^\n]*%+1%.2k"), "Large additions were not abbreviated")
	assert(listing:match("deleted%.lua[^\n]*−1"), "Missing deleted line count")
	assert(
		listing:find("one/shared.lua", 1, true) and listing:find("two/shared.lua", 1, true),
		"Duplicate names need parent context"
	)
	assert(listing:find("unique.lua", 1, true) and not listing:find("nested/", 1, true), "Unnecessary path prefix")
	local function count_edge()
		for _, row in ipairs(vim.api.nvim_buf_get_lines(0, 0, -1, false)) do
			local prefix = row:match("^(.-sample%.lua.-−3)")
			if prefix then
				return vim.fn.strdisplaywidth(prefix)
			end
		end
	end
	local initial = assert(count_edge())
	assert(initial >= vim.api.nvim_win_get_width(0) - 4, "Counts are not aligned to the results edge")
	fzf.utils.fzf_winobj():toggle_fullscreen()
	wait(function()
		local edge = count_edge()
		return edge and edge > initial and edge >= vim.api.nvim_win_get_width(0) - 4
	end, "Counts did not follow the results edge after resizing")
	local theme = require("dotfiles-theme").components()
	local lua_icon = assert(require("nvim-web-devicons").get_icon("sample.lua", "lua"))
	for file, component in pairs({
		["added.lua"] = "git.hunk.add",
		["sample.lua"] = "git.file.modified",
		["deleted.lua"] = "git.file.deleted",
		['new "file".lua'] = "git.file.untracked",
	}) do
		local prefix = theme[component].symbol .. "[^\n]*" .. lua_icon
		assert(listing:match(prefix .. "[^\n]*" .. vim.pesc(file)), "Missing Git or file icon for " .. file)
	end
	local function select(file, content, expected, exact)
		vim.api.nvim_chan_send(vim.bo.channel, "\21" .. file)
		local buf
		wait(function()
			local win = fzf.utils.fzf_winobj()
			buf = win and win._previewer and win._previewer.preview_bufnr
			if not buf or not vim.api.nvim_buf_is_valid(buf) then
				return false
			end
			local cache = require("gitsigns.cache").cache[buf]
			return cache
				and cache.file == repo .. "/" .. file
				and table.concat(vim.api.nvim_buf_get_lines(buf, 0, -1, false), "\n"):find(content, 1, true)
		end, "Native file preview missing for " .. file)
		assert(buf ~= source and vim.bo[buf].buftype ~= "terminal", "Preview replaced the editing buffer")
		assert(vim.wo[fzf.utils.fzf_winobj().preview_winid].signcolumn == "yes:1", "Preview hides the Git gutter")
		wait(function()
			return vim.bo[buf].syntax == "lua" or vim.treesitter.highlighter.active[buf] ~= nil
		end, "Native Lua highlighting missing")
		wait(function()
			local groups = {}
			for _, ns in pairs(vim.api.nvim_get_namespaces()) do
				for _, mark in ipairs(vim.api.nvim_buf_get_extmarks(buf, ns, 0, -1, { details = true })) do
					local group = mark[4].sign_hl_group
					if group then
						groups[mark[2] + 1] = groups[mark[2] + 1] or {}
						groups[mark[2] + 1][group] = true
					end
				end
			end
			for line, group in pairs(expected) do
				if not groups[line] or not groups[line][group] then
					return false
				end
			end
			if exact then
				for line in pairs(groups) do
					if not expected[line] then
						return false
					end
				end
			end
			return true
		end, "Git sign layers missing for " .. file)
		previews[buf] = true
		return buf
	end
	local sample = select("sample.lua", "local unsaved_change = 8", {
		[2] = "DotfilesGitBranchChange",
		[5] = "GitSignsStagedChange",
		[8] = "GitSignsChange",
	}, true)
	assert(not vim.bo[sample].endofline, "Loaded preview invented a final newline")
	local no_newline = select("no-newline.lua", "local value = 2", { [2] = "GitSignsChange" }, true)
	assert(not vim.bo[no_newline].endofline, "Disk preview invented a final newline")
	local crlf = select("crlf.lua", "local value = 2", { [2] = "GitSignsChange" }, true)
	assert(vim.bo[crlf].fileformat == "dos", "Disk preview lost CRLF metadata")
	select("added.lua", "local added_file = 'edited again'", { [1] = "DotfilesGitBranchAdd" })
	select('new "file".lua', "local new_file = true", { [1] = "GitSignsUntracked" })
	assert(
		select("sample.lua", "local unsaved_change = 8", { [5] = "GitSignsStagedChange" }) == sample,
		"Revisiting the file did not preserve the native preview cache"
	)
	vim.api.nvim_chan_send(vim.bo.channel, "\r")
	wait(function()
		return vim.api.nvim_get_current_buf() == source
	end, "Status prefix broke file selection")
	assert(vim.api.nvim_win_get_cursor(0)[1] == 2, "Selection did not jump to the first changed line")
	assert(vim.bo[source].modified, "Picker lost unsaved edits")
	assert(vim.api.nvim_buf_get_lines(source, 7, 8, false)[1] == "local unsaved_change = 8")
	vim.api.nvim_buf_set_lines(source, 0, -1, false, { "local shortened = true" })
	keys(",cf")
	wait(function()
		return vim.bo.buftype == "terminal"
			and table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), "\n"):find("sample.lua", 1, true)
	end, "Picker did not reopen for the shortened unsaved buffer")
	select("sample.lua", "local shortened = true", {})
	vim.api.nvim_chan_send(vim.bo.channel, "\r")
	wait(function()
		return vim.api.nvim_get_current_buf() == source
	end, "Shortened unsaved buffer was not selected")
	assert(vim.api.nvim_win_get_cursor(0)[1] == 1, "Disk hunk jumped past the shortened unsaved buffer")
	fzf.fzf_exec({ "cleanup" }, { previewer = false, no_hide = true })
	wait(function()
		return vim.bo.buftype == "terminal"
			and table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), "\n"):find("cleanup", 1, true)
	end, "Cleanup picker did not become ready")
	wait(function()
		for buf in pairs(previews) do
			if vim.api.nvim_buf_is_valid(buf) or require("gitsigns.cache").cache[buf] then
				return false
			end
		end
		return true
	end, "Discarding the picker retained scratch buffers or Git attachments")
	vim.api.nvim_chan_send(vim.bo.channel, "\3")
	wait(function()
		return vim.api.nvim_get_current_buf() == source and not fzf.utils.fzf_winobj()
	end, "Cleanup picker did not close")
	local function status_rows()
		return table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), "\n")
	end
	git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
	git("branch", "-m", "feature/$limit")
	for _, mapping in ipairs({ ",bp", ",gc", ",bc" }) do
		keys(mapping)
		wait(function()
			return vim.bo.buftype == "terminal" and status_rows():find("sample.lua  L1", 1, true)
		end, "Missing compact patch heading for " .. mapping)
		assert(not status_rows():find("diff --git", 1, true), "Raw patch leaked into " .. mapping)
		vim.api.nvim_chan_send(vim.bo.channel, "\3")
		wait(function()
			return vim.api.nvim_get_current_buf() == source
		end, "Picker did not close for " .. mapping)
	end
	keys(",sr")
	wait(function()
		return vim.bo.buftype == "terminal" and status_rows():find('new "file".lua', 1, true)
	end, "Root Git status lost the quoted path")
	assert(status_rows():match("sample%.lua[^\n]*%+2 +−2"), "Status counts should compare against HEAD")
	local changed = theme["git.file.modified"].symbol
	assert(
		status_rows():match(changed .. "[^\n]*" .. changed .. "[^\n]*sample%.lua"),
		"Missing staged and unstaged icons"
	)
	assert(status_rows():match(theme["git.file.untracked"].symbol .. '[^\n]*new "file"%.lua'), "Missing untracked icon")
	vim.api.nvim_chan_send(vim.bo.channel, "newfile")
	wait(function()
		return status_rows():find("+local new_file = true", 1, true) and status_rows():find("L1", 1, true)
	end, "Missing compact preview for the untracked file")
	assert(not status_rows():find("sample.lua", 1, true), "Git status filter did not narrow the list")
	assert(not status_rows():find("with spaces/", 1, true), "Preview printed the absolute path")
	assert(not status_rows():find("│+local", 1, true), "Preview included the full pager's number gutter")
	vim.api.nvim_chan_send(vim.bo.channel, "\r")
	wait(function()
		return vim.api.nvim_buf_get_name(0) == repo .. '/new "file".lua'
	end, "Git status opened the wrong file")

	vim.fn.mkdir(repo .. "/sub [dir]")
	write("sub [dir]/inside.lua", { "return true" })
	vim.cmd.cd(vim.fn.fnameescape(repo .. "/sub [dir]"))
	keys(",sf")
	wait(function()
		return vim.bo.buftype == "terminal" and status_rows():find("inside.lua", 1, true)
	end, "Nested Git status did not open")
	assert(not status_rows():find("sample.lua", 1, true), "Nested status escaped its directory")
	vim.api.nvim_chan_send(vim.bo.channel, "\19")
	wait(function()
		return status_rows():find(theme["git.hunk.add"].symbol .. "[^\n]*inside%.lua")
	end, "Staging did not refresh the status icon")
	git("ls-files", "--error-unmatch", "--", "sub [dir]/inside.lua")
	vim.api.nvim_chan_send(vim.bo.channel, "\3")
	wait(function()
		return vim.bo.buftype ~= "terminal"
	end, "Status picker did not close")
	print("Changed files: native syntax, Git sign layers, status prefixes, selection and cleanup passed")
end
local ok, err = xpcall(workflow, debug.traceback)
fzf.win.unhide()
if vim.bo.buftype == "terminal" then
	vim.api.nvim_chan_send(vim.bo.channel, "\3")
	vim.wait(1000, function()
		return not fzf.utils.fzf_winobj()
	end, 10)
end
fzf.win.close()
vim.cmd("silent! %bwipeout!")
vim.fn.delete(repo, "rf")
if not ok then
	io.stderr:write(err .. "\n")
	vim.cmd.cquit(1)
end
vim.cmd("qa!")

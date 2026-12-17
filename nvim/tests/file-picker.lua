-- Run: python3 scripts/test-nvim-file-picker.py --check editor
local checkout = vim.fn.getcwd()
local plugins = assert(vim.env.NVIM_TEST_PLUGIN_ROOT)
vim.opt.rtp:prepend(checkout .. "/nvim")
for _, name in ipairs({ "fzf-lua", "nvim-web-devicons", "oil.nvim", "nvim-tree.lua" }) do
	vim.opt.rtp:append(plugins .. "/" .. name)
end
vim.g.mapleader = " "
vim.o.columns = 140
vim.o.lines = 40
vim.o.swapfile = false
vim.o.hidden = true
vim.cmd("filetype plugin indent on")
vim.cmd("syntax enable")
require("fzfconfig")
assert(not package.loaded.snacks, "file selection must not require Snacks")
local root = vim.fn.tempname() .. " with spaces"
vim.fn.mkdir(root, "p")
root = assert(vim.uv.fs_realpath(root))
local function write(path, lines)
	vim.fn.mkdir(vim.fs.dirname(root .. "/" .. path), "p")
	vim.fn.writefile(lines or { "# " .. path }, root .. "/" .. path)
end
write("Makefile")
write("long-directory-name/Makefile")
write("a/b/Makefile")
write("makefile.lower")
write(".hidden/Makefile")
write("ignored/Makefile")
write(".scratch/Makefile")
write(".scratch/notes.txt")
write("a/local/Makefile")
write("node_modules/Makefile")
write("vendor/Makefile")
write(".gitignore", { "ignored/", ".scratch/", "a/local/", "node_modules/" })
for _, command in ipairs({
	{ "git", "-C", root, "init", "--quiet" },
	{
		"git",
		"-C",
		root,
		"add",
		"Makefile",
		"a/b/Makefile",
		"long-directory-name/Makefile",
		"makefile.lower",
		"vendor/Makefile",
		".hidden/Makefile",
		".gitignore",
	},
}) do
	local result = vim.system(command):wait()
	assert(result.code == 0, result.stderr)
end
local initial = vim.system({
	"git",
	"-C",
	root,
	"-c",
	"user.name=Fixture",
	"-c",
	"user.email=fixture@example.invalid",
	"commit",
	"-qm",
	"Initial fixture",
}):wait()
assert(initial.code == 0, initial.stderr)
local branch_point = vim.system({ "git", "-C", root, "update-ref", "refs/remotes/origin/main", "HEAD" }):wait()
assert(branch_point.code == 0, branch_point.stderr)
write("Makefile", { "# changed" })
local branch = vim.system({
	"git",
	"-C",
	root,
	"-c",
	"user.name=Fixture",
	"-c",
	"user.email=fixture@example.invalid",
	"commit",
	"-qam",
	"Branch change",
}):wait()
assert(branch.code == 0, branch.stderr)
write("Makefile", { "# changed", "# added" })
-- A Git-decorated file must retain its depth/visit tie-break against clean paths.
write("long-directory-name/Makefile", { "# modified" })
write(".git/Makefile")
vim.cmd.cd(root)
local function window()
	return require("fzf-lua.utils").fzf_winobj()
end
local function terminal()
	local win = window()
	if not win or not vim.api.nvim_buf_is_valid(win.fzf_bufnr) then
		return ""
	end
	return table.concat(vim.api.nvim_buf_get_lines(win.fzf_bufnr, 0, -1, false), "\n")
end
local function wait(predicate, message)
	assert(vim.wait(vim.env.CI and 30000 or 1000, predicate, 20), message .. "\n" .. terminal())
end
local function send(keys)
	vim.api.nvim_chan_send(vim.b[window().fzf_bufnr].terminal_job_id, keys)
end
local function mapped(keys)
	vim.fn.maparg(" " .. keys, "n", false, true).callback()
	wait(function()
		return terminal():find("Makefile", 1, true) ~= nil
	end, "mapped file picker did not populate")
end
local function close()
	send("\3")
	wait(function()
		return window() == nil
	end, "picker did not close")
end
local function shell_files(query)
	local result = vim.system({
		"zsh",
		"-f",
		"-c",
		'source "$HOME/.files/zsh/fzf-options.zsh"; eval "$FZF_CTRL_T_COMMAND" | FZF_DEFAULT_OPTS="--scheme=path $FZF_DEFAULT_OPTS $FZF_CTRL_T_OPTS" fzf --filter="$1"',
		"zsh",
		query,
	}, { cwd = root, text = true }):wait()
	assert(result.code == 0, result.stderr)
	return vim.split(vim.trim(result.stdout), "\n", { plain = true })
end
local rows = shell_files("makefile")
assert(rows[1] == "Makefile", vim.inspect(rows))
assert(vim.fn.index(rows, "long-directory-name/Makefile") < vim.fn.index(rows, "a/b/Makefile"), vim.inspect(rows))
assert(vim.tbl_contains(rows, "makefile.lower"), "shell lowercase query must ignore case")
assert(not vim.tbl_contains(shell_files("Makefile"), "makefile.lower"), "shell uppercase query must respect case")
mapped("ff")
send("makefile")
wait(function()
	return terminal():find("makefile.lower", 1, true) ~= nil
end, "lowercase query must ignore case")
wait(function()
	local text = terminal()
	return text:match("Makefile[^\n]*%+2[^\n]*−1") ~= nil
end, "working-tree addition/removal counts did not appear")
local text = terminal()
assert(text:find("long-directory-name/Makefile", 1, true) < text:find("a/b/Makefile", 1, true), text)
send("\21+2")
wait(function()
	return terminal():find("0/8", 1, true) ~= nil
end, "Git counts must not affect file matching")
send("\21Makefile")
wait(function()
	return not terminal():find("makefile.lower", 1, true)
end, "uppercase query must respect case")
assert(terminal():find("Workspace❯", 1, true), terminal())
wait(function()
	local preview = window().preview_winid
	if not preview or not vim.api.nvim_win_is_valid(preview) then
		return false
	end
	local buf = vim.api.nvim_win_get_buf(preview)
	return vim.bo[buf].syntax == "make" or vim.treesitter.highlighter.active[buf] ~= nil
end, "native preview did not enable syntax highlighting")
assert(not terminal():find(".hidden/Makefile", 1, true), terminal())
assert(terminal():find(".scratch/Makefile", 1, true), terminal())
assert(terminal():find("ignored/Makefile", 1, true), terminal())
assert(not terminal():find("node_modules/Makefile", 1, true), terminal())
assert(not terminal():find("vendor/Makefile", 1, true), terminal())
assert(not terminal():find(".git/Makefile", 1, true), terminal())
assert(not terminal():find("notes.txt", 1, true), terminal())
-- A tracked dotfile is discoverable only after switching to Files + Hidden.
send("\21.hidden/Makefile")
wait(function()
	return terminal():find("0/8", 1, true) ~= nil
end, "tracked hidden file unexpectedly appeared in Workspace")
local previous = window()
send("\7")
wait(function()
	return window() ~= previous and terminal():find("1/7", 1, true) ~= nil
end, "Ctrl-G did not recover the tracked hidden file")
assert(terminal():find(".hidden/Makefile", 1, true), terminal())
send("\21Makefile")
wait(function()
	return terminal():find("vendor/Makefile", 1, true) ~= nil
end, "hidden scope did not include ordinary dependency files")
assert(terminal():find("Files + Hidden❯", 1, true), terminal())
assert(terminal():find("vendor/Makefile", 1, true), terminal())
assert(not terminal():find("ignored/Makefile", 1, true), terminal())
assert(not terminal():find(".scratch/Makefile", 1, true), terminal())
previous = window()
send("\7")
wait(function()
	return window() ~= previous and terminal():find("long-directory-name/Makefile", 1, true) ~= nil
end, "Ctrl-G did not narrow to normal files")
assert(terminal():find("Files❯", 1, true), terminal())
assert(not terminal():find(".hidden/Makefile", 1, true), terminal())
assert(not terminal():find("ignored/Makefile", 1, true), terminal())
-- A query with no matches should recover immediately when the scope expands.
send("\21.scratch/notes.txt")
wait(function()
	return terminal():find("0/5", 1, true) ~= nil
end, "artifact unexpectedly appears in normal files")
previous = window()
send("\7")
wait(function()
	return window() ~= previous and terminal():find("1/8", 1, true) ~= nil
end, "Ctrl-G did not recover the existing query in Workspace")
assert(terminal():find("Workspace❯", 1, true), terminal())
assert(terminal():find(".scratch/notes.txt", 1, true), terminal())
close()
for _ = 1, 4 do
	vim.cmd.edit(root .. "/a/b/Makefile")
	vim.cmd.enew()
end
require("file-picker").flush(true)
rows = shell_files("Makefile")
assert(rows[1] == "a/b/Makefile", "Ctrl-T did not share editor visits: " .. vim.inspect(rows))
mapped("ff")
send("Makefile")
wait(function()
	local screen = terminal()
	local frequent = screen:find("a/b/Makefile", 1, true)
	local shallow = screen:find("long-directory-name/Makefile", 1, true)
	return frequent and shallow and frequent < shallow
end, "file visits did not improve rank")
send("\21a/b/Makefile")
wait(function()
	return terminal():find("1/8", 1, true)
end, "exact path did not narrow to one file")
send("\r")
wait(function()
	return vim.bo.buftype == "" and vim.api.nvim_buf_get_name(0) == root .. "/a/b/Makefile"
end, "confirm did not open the file")
vim.o.columns = 80
vim.o.lines = 24
mapped("fr")
wait(function()
	return terminal():find("1/1", 1, true)
end, "current-directory picker did not populate")
assert(not terminal():find("long-directory-name", 1, true), terminal())
close()
vim.o.columns = 140
vim.o.lines = 40
mapped("fa")
assert(terminal():find("Workspace Artifacts", 1, true), terminal())
assert(not terminal():find("long-directory-name/Makefile", 1, true), terminal())
previous = window()
send("\7")
wait(function()
	return window() ~= previous and terminal():find("long-directory-name/Makefile", 1, true) ~= nil
end, "Ctrl-G did not return from artifact-only to Workspace")
close()
vim.cmd.cd(root .. "/a")
mapped("gf")
wait(function()
	return terminal():find("long-directory-name/Makefile", 1, true)
end, "Git picker lost repository-root scope")
close()
-- The global picker must find a visited file after leaving its project.
vim.cmd.cd(checkout)
mapped("fc")
assert(terminal():find("Makefile", 1, true), "global history lost the visited file")
close()
-- Both installed browsers enter the shared picker with their own directory scope.
require("oil").setup({})
require("oil").open(root .. "/a")
wait(function()
	return vim.bo.filetype == "oil"
end, "Oil did not open")
mapped("ff")
assert(terminal():find("Workspace❯", 1, true), terminal())
assert(terminal():find("local/Makefile", 1, true), terminal())
assert(not terminal():find("ignored/Makefile", 1, true), terminal())
close()
vim.cmd.enew()
require("nvim-tree").setup({})
require("nvim-tree.api").tree.open({ path = root .. "/a" })
wait(function()
	return vim.bo.filetype == "NvimTree"
end, "nvim-tree did not open")
vim.api.nvim_win_set_cursor(0, { 1, 0 })
mapped("fa")
assert(terminal():find("local/Makefile", 1, true), terminal())
assert(not terminal():find("ignored/Makefile", 1, true), terminal())
close()
require("nvim-tree.api").tree.close()
require("file-picker").flush(true)
vim.fn.delete(root, "rf")
print("file picker: FzfLua, smart case, depth, visits, global history, Ctrl-G, confirm and narrow layout passed")
vim.cmd("qa!")

local M = {}
local root = vim.fn.fnamemodify(vim.fn.resolve(debug.getinfo(1, "S").source:sub(2)), ":h:h:h")
local helper = root .. "/scripts/file-history.py"
local queued, pending, scheduled = {}, {}, false
local modes = {
	workspace = { prompt = "Workspace", next = "hidden", workspace = true },
	hidden = { prompt = "Files + Hidden", next = "files", hidden = true },
	files = { prompt = "Files", next = "workspace" },
	artifacts = { prompt = "Workspace Artifacts", next = "workspace", artifacts = true },
}

local function report(result)
	if result.code ~= 0 then
		vim.schedule(function()
			vim.notify("File history: " .. (result.stderr or "recording failed"), vim.log.levels.ERROR)
		end)
	end
end

function M.flush(wait)
	scheduled = false
	if #queued > 0 then
		local batch = queued
		queued = {}
		local entry = {}
		entry.job = vim.system({ "python3", helper, "record", "--stdin" }, {
			stdin = vim.json.encode(batch),
			text = true,
		}, function(result)
			entry.done = true
			report(result)
		end)
		pending[#pending + 1] = entry
	end
	-- Waiting pumps Neovim's event loop; a deferred batch may reenter this function.
	local processing = pending
	pending = {}
	local remaining = {}
	for _, entry in ipairs(processing) do
		if wait and not entry.done then
			entry.job:wait(5000)
		end
		if not entry.done then
			remaining[#remaining + 1] = entry
		end
	end
	vim.list_extend(pending, remaining)
end

function M.setup()
	local group = vim.api.nvim_create_augroup("DotfilesFileHistory", { clear = true })
	local function visit()
		local file = vim.api.nvim_buf_get_name(0)
		if vim.bo.buftype ~= "" or not vim.bo.buflisted or vim.fn.filereadable(file) ~= 1 then
			return
		end
		queued[#queued + 1] = file
		if not scheduled then
			scheduled = true
			vim.defer_fn(M.flush, 200)
		end
	end
	vim.api.nvim_create_autocmd("BufEnter", { group = group, callback = visit })
	vim.api.nvim_create_autocmd("VimLeavePre", {
		group = group,
		callback = function()
			M.flush(true)
		end,
	})
	-- Keep the browsers' native editing/navigation intact. Their scoped file
	-- searches use the same modes as the normal editor picker.
	vim.api.nvim_create_autocmd("FileType", {
		group = group,
		pattern = { "oil", "NvimTree" },
		callback = function(event)
			local function browse(mode)
				local cwd
				if vim.bo[event.buf].filetype == "oil" then
					cwd = require("oil").get_current_dir(event.buf)
				else
					local node = require("nvim-tree.api").tree.get_node_under_cursor()
					if node then
						cwd = vim.fn.isdirectory(node.absolute_path) == 1 and node.absolute_path
							or vim.fs.dirname(node.absolute_path)
					end
				end
				if not cwd then
					vim.notify("No local directory selected", vim.log.levels.WARN)
					return
				end
				if vim.bo[event.buf].filetype == "NvimTree" then
					for _, win in ipairs(vim.api.nvim_tabpage_list_wins(0)) do
						if
							vim.api.nvim_win_get_config(win).relative == ""
							and vim.bo[vim.api.nvim_win_get_buf(win)].buftype == ""
						then
							vim.api.nvim_set_current_win(win)
							break
						end
					end
				end
				M.files({ cwd = cwd, mode = mode })
			end
			vim.keymap.set("n", "<leader>ff", function()
				browse("workspace")
			end, { buffer = event.buf, desc = "Find files in browser directory" })
			vim.keymap.set("n", "<leader>fa", function()
				browse("artifacts")
			end, { buffer = event.buf, desc = "Find workspace artifacts in browser directory" })
		end,
	})
	visit()
end

function M.files(opts)
	M.flush(true)
	opts = vim.deepcopy(opts or {})
	if opts.follow == nil then
		opts.follow = true
	end
	local mode = not opts.git and not opts["global"] and assert(modes[opts.mode or "workspace"])
	local empty_artifacts = false
	if mode then
		opts.cwd = opts.cwd or vim.fn.getcwd()
		opts.hidden = mode.hidden or false
		opts.no_ignore = false
		opts.artifacts = mode.artifacts or false
		opts.workspace = mode.workspace or false
		if opts.artifacts then
			local result = vim.system({ "git", "-C", opts.cwd, "rev-parse", "--is-inside-work-tree" }, { text = true })
				:wait()
			if result.code ~= 0 or vim.trim(result.stdout) ~= "true" then
				vim.notify("Workspace artifacts require a Git worktree", vim.log.levels.WARN)
				-- Keep the query and the mode cycle usable outside Git.
				empty_artifacts = true
			end
		end
	end
	if opts.git then
		local result = vim.system(
			{ "git", "-C", opts.cwd or vim.fn.getcwd(), "rev-parse", "--show-toplevel" },
			{ text = true }
		)
			:wait()
		if result.code ~= 0 then
			vim.notify(result.stderr, vim.log.levels.ERROR)
			return
		end
		opts.cwd = result.stdout:gsub("\n$", "")
	end
	local command = { "python3", helper, "files" }
	for _, flag in ipairs({ "global", "hidden", "no_ignore", "git", "artifacts", "workspace" }) do
		if opts[flag] then
			command[#command + 1] = "--" .. flag:gsub("_", "-")
		end
	end
	if not opts.follow then
		command[#command + 1] = "--no-follow"
	end
	local source = vim.deepcopy(opts)
	opts.actions = opts.actions or {}
	local function reopen(current, changes)
		local next_opts = vim.tbl_extend("force", source, changes, { query = current.last_query or "" })
		vim.schedule(function()
			M.files(next_opts)
		end)
	end
	-- FzfLua's default visibility toggles would bypass the fixed modes.
	opts.actions["alt-i"] = false
	opts.actions["alt-h"] = false
	opts.actions["alt-f"] = function(_, current)
		reopen(current, { follow = not source.follow })
	end
	if mode then
		opts.actions["ctrl-g"] = function(_, current)
			reopen(current, { mode = mode.next })
		end
	end
	opts.cmd = empty_artifacts and "printf ''" or table.concat(vim.tbl_map(vim.fn.shellescape, command), " ")
	-- The helper owns fd flags; FzfLua must not insert them before Python's script.
	opts.raw_cmd = opts.cmd
	opts.fzf_opts = vim.tbl_extend(
		"force",
		opts.fzf_opts or {},
		{ ["--tiebreak"] = "index", ["--smart-case"] = true, ["--keep-right"] = true }
	)
	-- FzfLua normally replaces the prompt with cwd; show scope separately.
	opts.cwd_prompt = false
	opts.cwd_header = true
	opts.prompt = (opts["global"] and "Frecent Files" or mode and mode.prompt or "Files") .. "❯ "
	return require("fzf-lua").files(opts)
end

return M

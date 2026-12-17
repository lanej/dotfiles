local fzf_lua = require("fzf-lua")
local actions = require("fzf-lua.actions")
local files = require("file-picker")
local history_pointer = "▌"
local diff_pager = vim.fn.executable("dotfiles-diff") == 1 and "dotfiles-diff --preview" or "cat"
files.setup()

-- Each row is just a branch name. Let fzf quote it instead of interpolating it into a shell command.
local function branch_previewer()
	local preview = require("fzf-lua.previewer.fzf").base:extend()
	function preview:cmdline()
		return "git diff --stat --summary --color -p "
			.. '"$(git merge-base --fork-point "$(git symbolic-ref refs/remotes/origin/HEAD)")"...{} -- | '
			.. diff_pager
	end
	return preview
end

require("fzf-lua").setup({
	ui_select = {},
	-- NOTE: Forcing fzf instead of sk to avoid NVIM_LISTEN_ADDRESS issue (ibhagwan/fzf-lua#1812)
	fzf_bin = "fzf",
	fzf_colors = true,
	-- Keep plain matches themed; syntax providers add underline emphasis below.
	highlights = { fzf_colors = true },
	command_history = {
		fzf_colors = true,
		-- Keep the pointer and parser coupled: Vim syntax cannot parse this gutter.
		fzf_opts = { ["--pointer"] = history_pointer },
		_treesitter = function(line)
			local prefix = history_pointer .. " "
			if line:sub(1, #prefix) == prefix then
				return "foo.vim", nil, { text = line:sub(#prefix + 1), start_col = #prefix }
			end
			return "foo.vim", nil, line
		end,
	},
	search_history = { fzf_colors = true },
	files = {
		fzf_colors = {
			true,
			-- The pointer indicates the current row; preserve file/status colors.
			["bg+"] = { "bg", "FzfLuaFzfNormal" },
			["fg+"] = { "fg", "FzfLuaFzfNormal", "regular" },
			["hl+"] = { "fg", "FzfLuaFzfMatch", "regular" },
		},
		cmd = "fd --type f --follow --hidden --exclude .git",
		file_icons = true,
		color_icons = true,
	},
	defaults = {
		compat_warn = false,
		fzf_opts = {
			["--smart-case"] = true,
			-- Prefer shorter paths when fuzzy match scores are equal.
			["--tiebreak"] = "length,pathname",
		},
	},
	keymap = {
		builtin = {
			["<C-f>"] = "toggle-fullscreen",
			["<C-h>"] = "toggle-preview",
			["<C-r>"] = "toggle-preview-cw",
			["<C-j>"] = "half-page-down",
			["<C-k>"] = "half-page-up",
		},
		fzf = {
			["ctrl-b"] = "toggle-all",
		},
	},
	winopts = {
		border = "single",
		-- Underlines survive syntax foregrounds without changing selection colors.
		treesitter = {
			enabled = true,
			fzf_colors = {
				["hl"] = "-1:regular:underline",
				["hl+"] = "-1:regular:underline",
			},
		},
		preview = {
			layout = "flex",
			-- WHY: Keep search results full-width until both panes have room.
			flip_columns = 180,
			vertical = "down:45%", -- vertical preview when flipped (results top, preview bottom)
			horizontal = "right:50%", -- horizontal preview default (results left, preview right)
		},
	},
	grep = {
		-- Ripgrep underlines keep live matches visible through source syntax colors.
		-- Leave grep's fallback at its native Tree-sitter auto-disable setting.
		_treesitter = vim.fn.executable("rg") == 1 and true or 1,
		rg_opts = "--colors=match:none --colors=match:style:underline "
			.. require("fzf-lua.config").defaults.grep.rg_opts,
		-- Shorten paths in grep results to save horizontal space for match text
		-- Using 2 chars per directory as a compromise between readability and space
		-- e.g., ~/.co/nv/lua/file.lua instead of ~/.config/nvim/lua/file.lua
		path_shorten = 2, -- shorten to 2 chars per directory (more readable than 1)
		rg_glob = true, -- enable glob parsing
	},
	lsp = {
		document_symbols = require("navigation-ui").symbols(true),
		workspace_symbols = require("navigation-ui").symbols(false),
		code_actions = require("code-action-preview").options(),
	},
	-- winopts = {
	--   height  = 0.85,             -- window height
	--   width   = 0.80,             -- window width
	--   row     = 0.35,             -- window row position (0=top, 1=bottom)
	--   col     = 0.50,             -- window col position (0=left, 1=right)
	--   preview = {
	--     vertical   = 'down:62%',  -- up|down:size
	--     horizontal = 'right:62%', -- right|left:size
	--   },
	-- },
	buffers = {
		sort_lastused = true,
		ignore_current_buffer = true,
	},
	previewers = {
		git_diff = {
			-- fzf-lua supplies an absolute path. --no-index prints it verbatim.
			cmd_untracked = [[file=%s; git diff --color --no-index --no-prefix -- /dev/null "${file#"$PWD"/}"]],
		},
	},
	git = {
		branches = {
			prompt = "Branches❯ ",
			cmd = "git for-each-ref --format='%(refname:short)' --sort=-committerdate refs/heads/ | grep -v 'phabricator'",
			preview = false,
			previewer = { _ctor = branch_previewer },
			actions = {
				["default"] = {
					actions.git_switch,
					function(_)
						vim.cmd("ProsessionReset")
					end,
				},
			},
		},
		status = {
			preview_pager = diff_pager,
			actions = {
				["right"] = false,
				["left"] = false,
				["ctrl-x"] = { fn = actions.git_reset, reload = true },
				["ctrl-s"] = { fn = actions.git_stage_unstage, reload = true },
			},
		},
		diff = { preview_pager = diff_pager },
		bcommits = { preview_pager = diff_pager },
		commits = {
			preview_pager = diff_pager,
			actions = {
				["default"] = actions.git_buf_edit,
				["ctrl-s"] = actions.git_buf_split,
				["ctrl-v"] = actions.git_buf_vsplit,
				["ctrl-t"] = actions.git_buf_tabedit,
				["ctrl-c"] = actions.git_checkout,
			},
		},
	},
})

-- Registers (paste register or apply macro)
local extract_register_from = function(result)
	-- `selected[1]` is going to be "[2] contents of register 2"
	return result:match("^%[(.)%]")
end

vim.keymap.set("n", "<leader>rp", function()
	fzf_lua.registers({
		actions = {
			["default"] = function(selected)
				local register = extract_register_from(selected[1])
				vim.cmd('normal "' .. register .. "p")
			end,
			["@"] = function(selected)
				local register = extract_register_from(selected[1])
				vim.cmd("normal @" .. register)
			end,
		},
	})
end, {
	desc = "fzf_lua.registers",
})

-- Keymap to search for the word under the cursor using fzf-lua
vim.keymap.set("n", "<leader>aw", function()
	require("fzf-lua").grep_cword()
end, { noremap = true, silent = true })

-- Keymap to search for a pattern using fzf-lua
vim.keymap.set("n", "<leader>ag", function()
	require("fzf-lua").live_grep_resume({ cwd = vim.fn.expand("%:p:h") })
end, { noremap = true, silent = true })

-- Keymap to list available commands using fzf-lua
vim.keymap.set({ "n", "v" }, "<leader>ac", function()
	require("fzf-lua").commands()
end, { noremap = true, silent = true })

-- Keymap to list built-in commands using fzf-lua
vim.keymap.set("n", "<leader>ab", function()
	require("fzf-lua").builtin()
end, { noremap = true, silent = true })

-- Keymap to list lines in the current buffer using fzf-lua
vim.keymap.set("n", "<leader>al", function()
	require("fzf-lua").lines()
end, { noremap = true, silent = true })

-- Keymap to resume live grep search using fzf-lua
vim.keymap.set("n", "<leader>az", function()
	require("fzf-lua").live_grep_resume()
end, { noremap = true, silent = true })

-- Keymap to search for a pattern using fzf-lua
vim.keymap.set("n", "<leader>aa", function()
	require("fzf-lua").grep()
end, { noremap = true, silent = true })

-- Keymap to list tags in the current buffer using fzf-lua
vim.keymap.set("n", "<leader>at", function()
	require("fzf-lua").tags()
end, { noremap = true, silent = true })

-- File selection blends fuzzy matching with file visits; Ctrl-G cycles scope.
vim.keymap.set("n", "<leader>ff", function()
	files.files()
end, { noremap = true, silent = true, desc = "Find files" })

vim.keymap.set("n", "<leader>fa", function()
	files.files({ mode = "artifacts" })
end, { noremap = true, silent = true, desc = "Find workspace artifacts" })

-- Search from the current file's directory with the same ranking and modes.
vim.keymap.set("n", "<leader>fr", function()
	files.files({ cwd = vim.fn.expand("%:p:h") })
end, { noremap = true, silent = true, desc = "Find files in current directory" })

-- Keymap to list command history using fzf-lua
vim.keymap.set("n", "<leader>rr", function()
	require("fzf-lua").command_history()
end, { noremap = true, silent = true })

-- Previously opened files, ranked by match quality and frequency/recency.
vim.keymap.set("n", "<leader>fc", function()
	files.files({ ["global"] = true })
end, { noremap = true, silent = true })

-- Keymap to list lines in the current buffer using fzf-lua
vim.keymap.set("n", "<leader>bl", function()
	require("fzf-lua").blines()
end, {
	noremap = true,
	silent = true,
})

-- Keymap to list tags in the current buffer using fzf-lua
vim.keymap.set("n", "<leader>bt", function()
	require("fzf-lua").btags()
end, { noremap = true, silent = true })

-- Keymap to list git commits for the current buffer using fzf-lua
vim.keymap.set("n", "<leader>bc", function()
	require("fzf-lua").git_bcommits()
end, { noremap = true, silent = true })

-- Tracked files use the same learned ranking.
vim.keymap.set("n", "<leader>gf", function()
	files.files({ git = true })
end, { noremap = true, silent = true })

local function git_status(directory, toggle)
	local root = vim.fs.root(directory, ".git")
	if not root then
		vim.notify("Not in a git repository", vim.log.levels.ERROR)
		return
	end
	root = vim.uv.fs_realpath(root) or root
	local relative = vim.fs.relpath(root, vim.uv.fs_realpath(directory) or directory) or "."
	local changed = require("changed-files")
	local function pick(scope, query)
		-- Start Git before fzf opens. A resize can request rows while Git is still running.
		local snapshot, pending
		local function load_status()
			local waiting = {}
			snapshot, pending = nil, waiting
			require("picker-git").status(root, scope, function(data)
				if pending == waiting then
					snapshot, pending = data, nil
				end
				for _, render in ipairs(waiting) do
					render()
				end
			end)
		end
		load_status()
		local function refresh(action, desc)
			return {
				reload = true,
				desc = desc,
				fn = function(selected, opts)
					action(selected, opts)
					load_status()
				end,
			}
		end
		local bindings = {
			default = actions.file_edit,
			["ctrl-s"] = refresh(actions.git_stage_unstage, "[un-]stage"),
			["ctrl-x"] = refresh(actions.git_reset, "reset"),
		}
		if toggle then
			bindings["ctrl-g"] = function(_, opts)
				vim.schedule(function()
					pick(scope == "." and relative or ".", opts.last_query)
				end)
			end
		end
		fzf_lua.git_status({
			cwd = root,
			cmd = function(cb)
				local win = fzf_lua.utils.fzf_winobj()
				local function render()
					if not snapshot or win ~= fzf_lua.utils.fzf_winobj() or not win:validate() then
						cb()
						return
					end
					changed.rows(cb, snapshot)
				end
				if pending then
					table.insert(pending, render)
				else
					render()
				end
			end,
			prompt = "GitStatus(" .. (scope == "." and "root" or scope) .. ")❯ ",
			query = query or "",
			multiprocess = false,
			fn_preprocess = false,
			fn_transform = false,
			keymap = changed.resize,
			fzf_opts = changed.layout(true),
			actions = bindings,
		})
	end
	pick(relative)
end

vim.keymap.set("n", "<leader>sf", function()
	git_status(vim.fn.getcwd(), true)
end, { desc = "Git status (Ctrl-G toggles repository root)" })

-- Keymap to list quickfix items using fzf-lua
vim.keymap.set("n", "<leader>qf", function()
	require("fzf-lua").quickfix()
end, { noremap = true, silent = true })

-- Keymap to list buffers using fzf-lua
vim.keymap.set("n", "<leader>bb", function()
	require("fzf-lua").buffers()
end, { noremap = true, silent = true })

-- Keymap to list git commits using fzf-lua
vim.keymap.set("n", "<leader>gc", function()
	require("fzf-lua").git_commits()
end, { noremap = true, silent = true })

-- Keymap to list git branches using fzf-lua
vim.keymap.set("n", "<leader>bp", function()
	require("fzf-lua").git_branches()
end, { noremap = true, silent = true })

-- Keymap to list document symbols using fzf-lua
vim.keymap.set("n", "<leader>bs", function()
	require("navigation").buffer_symbols()
end, { noremap = true, silent = true })

-- Keymap to list incoming calls using fzf-lua
vim.keymap.set("n", "<leader>cj", function()
	require("fzf-lua").lsp_incoming_calls()
end, { noremap = true, silent = true })

-- Keymap to list typedefs
vim.keymap.set("n", "<leader>ct", function()
	require("fzf-lua").lsp_typedefs()
end, { noremap = true, silent = true })

-- Keymap to list outgoing calls using fzf-lua
vim.keymap.set("n", "<leader>ck", function()
	require("fzf-lua").lsp_outgoing_calls()
end, { noremap = true, silent = true })

vim.keymap.set({ "n", "v" }, "<leader>cr", function()
	require("navigation").references()
end, {
	noremap = true,
	silent = true,
})

vim.keymap.set({ "n", "v" }, "<leader>cd", function()
	require("navigation").goto_definition()
end, {
	noremap = true,
	silent = true,
})

-- Keymap to list implementation calls using fzf-lua
vim.keymap.set("n", "<leader>cy", function()
	require("navigation").implementations()
end, { noremap = true, silent = true })

-- Keymap to list workspace symbols using fzf-lua
vim.keymap.set("n", "<leader>ws", function()
	require("navigation").workspace_symbols()
end, { noremap = true, silent = true })

vim.keymap.set("n", "<leader>wd", function()
	require("fzf-lua").diagnostics_workspace({
		winopts = { preview = { vertical = "up:68%" } },
	})
end, { noremap = true, silent = true })

vim.keymap.set("n", "<leader>bd", function()
	require("fzf-lua").diagnostics_document({
		winopts = { preview = { vertical = "up:68%" } },
	})
end, { noremap = true, silent = true })

vim.keymap.set("n", "<leader>ss", function()
	require("fzf-lua").spell_suggest()
end, { noremap = true, silent = true })
vim.keymap.set("n", "<leader>jj", function()
	require("fzf-lua").jumps()
end, { noremap = true, silent = true })
vim.keymap.set("n", "<leader>ah", function()
	require("fzf-lua").help_tags()
end, {
	noremap = true,
	silent = true,
})

vim.keymap.set({ "n", "v" }, "<leader>ca", function()
	require("fzf-lua").lsp_code_actions()
end, {
	noremap = true,
	silent = true,
})

vim.keymap.set({ "n" }, "<leader>dc", function()
	require("fzf-lua").fzf_exec({
		prompt = "Diff Comments> ",
		previewer = false,
		-- preview = require 'fzf-lua'.shell.raw_preview_action_cmd(function(items) return vim.inspect(items) end),
		fn_transform = function(x)
			return require("fzf-lua").make_entry.file(x, { file_icons = true, color_icons = true })
		end,
	}, function(callback)
		local comments = require("phab").get_comments()
		print(vim.inspect(comments))

		for _, comment in ipairs(comments) do
			callback(comment.author .. ": " .. comment.comment)
		end

		callback()
	end)
end, { noremap = true, silent = true })

vim.keymap.set("n", "<leader>cf", function()
	require("changed-files").pick()
end, { noremap = true, silent = true, desc = "Changed files" })

-- Jump into a git worktree
vim.keymap.set("n", "<leader>gw", function()
	require("worktree-picker").pick()
end, { noremap = true, silent = true, desc = "fzf git worktrees" })

vim.keymap.set("n", "<leader>sr", function()
	git_status(vim.fn.expand("%:p:h"), false)
end, { desc = "Git status relative to current buffer directory" })

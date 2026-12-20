return {
	require("copydesk-spec"),
	require("beads.spec"),
	{
		"m00qek/baleia.nvim",
		ft = "zellij-scrollback",
		config = function()
			require("zellij-scrollback").setup()
		end,
	},
	{
		"lanej/hotreload.nvim",
		opts = {
			-- Uses fs_event watchers by default (no polling)
			silent = true,
		},
	},
	{
		"esensar/nvim-dev-container",
		dependencies = "nvim-treesitter/nvim-treesitter",
		config = function()
			require("devcontainerconfig")
		end,
	},
	{
		"lanej/vim-prosession",
		dependencies = "tpope/vim-obsession",
		init = function()
			-- Set minimum window sizes before session restoration
			vim.opt.winminheight = 1
			vim.opt.winminwidth = 1

			-- Don't save window sizes in sessions - let focus.nvim handle sizing
			vim.opt.sessionoptions:remove("winsize")

			vim.g.prosession_per_branch = 1
			vim.g.prosession_tmux_title = 1
			vim.g.prosession_tmux_title_format = "@@@"
		end,
	},
	{
		"vim-test/vim-test",
		config = function()
			vim.g["test#strategy"] = "neovim"

			-- Set test executable for various languages
			vim.g["test#ruby#minitest#executable"] = "bundle exec ruby -Itest/"

			-- Use gotestsum instead of go test for colorful output
			vim.g["test#go#gotest#executable"] = "gotestsum --"
			vim.g["test#go#gotest#options"] = {
				nearest = "-v",
				file = "-v",
			}

			vim.g["test#rust#cargotest#options"] = {
				nearest = "-- --nocapture",
			}

			vim.g["test#python#pytest#options"] = {
				nearest = "-s",
				file = "-s",
			}

			vim.g["test#ruby#rspec#options"] = {
				nearest = "--format documentation",
				file = "--format documentation",
				suite = "--tag ~slow",
			}

			vim.g["test#typescript#jest#options"] = {
				nearest = "--verbose -e",
				file = "--verbose",
			}

			vim.g["test#python#runner"] = "pytest"
			vim.g["test#runner_commands"] = { "PyTest", "RSpec", "GoTest", "Minitest", "Jest" }

			-- Key mappings for test commands
			vim.keymap.set("n", "<leader>tf", ":TestFile<CR>", { noremap = true, silent = true })
			vim.keymap.set("n", "<leader>tl", ":TestLast<CR>", { noremap = true, silent = true })
			vim.keymap.set("n", "<leader>ts", ":TestSuite<CR>", { noremap = true, silent = true })
			vim.keymap.set("n", "<leader>tt", ":TestNearest<CR>", { noremap = true, silent = true })
			vim.keymap.set("n", "<leader>tu", ":TestNearest<CR>", { noremap = true, silent = true })
			-- Go debug nearest
			function _G.GoDebugNearest()
				vim.g.test_go_runner = "delve"
				vim.cmd("TestNearest")
				vim.cmd("unlet g:test_go_runner")
			end
		end,
	},
	{
		"subnut/nvim-ghost.nvim",
		cond = vim.env.SSH_TTY == nil,
		event = "VeryLazy",
		init = function()
			vim.g.nvim_ghost_autostart = 1

			-- SEE: https://github.com/subnut/nvim-ghost.nvim/issues/38
			vim.g.nvim_ghost_super_quiet = 1
		end,
	},
	{
		"folke/snacks.nvim",
		priority = 1000,
		lazy = false,
		init = function()
			require("mermaid").setup()
		end,
		opts = function(_, opts)
			require("zellij-snacks-image").setup()
			opts.image = vim.tbl_deep_extend(
				"force",
				opts.image or {},
				require("mermaid").image_options(opts.image and opts.image.cache)
			)
		end,
		config = function(_, opts)
			require("snacks").setup(opts)
			require("mermaid-sizing").setup()
		end,
	},
	{
		"joryeugene/dadbod-grip.nvim",
		opts = {
			completion = true,
			keymaps = {
				-- <C-CR> requires tmux `extended-keys on` to disambiguate from
				-- plain <CR>; this tmux config has it off, so bind a plain key
				-- instead of depending on that terminal capability.
				qpad_execute = "<leader>dr",
			},
		},
		init = function()
			require("duckdb-picker")
		end,
	},
}

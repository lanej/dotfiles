return {
	{
		"nvim-telescope/telescope-fzf-native.nvim",
		build = "make",
		enabled = false,
	},
	{
		"nvim-telescope/telescope.nvim",
		dependencies = {
			"nvim-lua/plenary.nvim",
			-- "nvim-telescope/telescope-fzf-native.nvim",
		},
		enabled = false,
		config = function()
			require("telescopeconfig")
		end,
	},
	{
		"ibhagwan/fzf-lua",
		dependencies = { "nvim-tree/nvim-web-devicons" },
		config = function()
			require("fzfconfig")
		end,
	},
	{
		"numToStr/Navigator.nvim",
		dependencies = { { "lanej/zellij-client.nvim", branch = "fix/attention-runtime-contract" } },
		config = function()
			require("pane-navigation").setup()
		end,
	},
	{
		"smoka7/hop.nvim",
		config = function()
			require("hopconfig")
		end,
	},
	{
		"ludovicchabant/vim-gutentags",
		init = function()
			require("tag-index").setup()
		end,
		event = { "BufReadPost", "BufNewFile" },
	},
	{
		"nvim-tree/nvim-tree.lua",
		dependencies = "nvim-tree/nvim-web-devicons",
		config = function()
			require("nvim-tree-config")
		end,
	},
	{
		-- use oil.nvim for mass file / directory editing
		"stevearc/oil.nvim",
		---@module 'oil'
		---@type oil.SetupOpts
		opts = {},
		-- Optional dependencies
		dependencies = {
			{ "echasnovski/mini.icons", opts = {} },
			"nvim-lua/plenary.nvim",
			"nvim-tree/nvim-web-devicons",
		},
		-- dependencies = { "nvim-tree/nvim-web-devicons" }, -- use if prefer nvim-web-devicons
		config = function()
			require("oil").setup({
				float = {
					border = "rounded",
					winblend = 10,
					padding = 5,
					highlights = {
						border = "Normal",
						background = "Normal",
					},
				},
			})
			vim.keymap.set("n", "<leader>wo", require("oil").open_float, { desc = "Open parent directory" })
		end,
		opts_extend = { "sources.default" },
	},
}

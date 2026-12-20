return {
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
}

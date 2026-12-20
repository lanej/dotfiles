return {
	"folke/which-key.nvim",
	{
		"numToStr/Comment.nvim",
		config = function()
			require("Comment").setup()
		end,
	},
	{
		"mbbill/undotree",
		config = function()
			vim.keymap.set("n", "<leader>bu", ":UndotreeToggle<CR>", { silent = true, noremap = true })
		end,
	},
	"tpope/vim-dotenv",
	"tpope/vim-eunuch",
	{
		"kylechui/nvim-surround",
		version = "*", -- Use for stability; omit to use `main` branch for the latest features
		event = "VeryLazy",
		config = true,
	},
	"tpope/vim-repeat",
	{
		"junegunn/vim-easy-align",
		config = function()
			vim.keymap.set({ "n", "x" }, "ga", "<Plug>(EasyAlign)")
		end,
	},
	{
		"folke/todo-comments.nvim",
		config = function()
			require("annotations").setup()
		end,
	},
}

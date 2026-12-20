local use_ghlite = require("dotfiles-config").enabled("features.nvim_ghlite")

return {
	{
		"tpope/vim-fugitive",
		config = function()
			vim.keymap.set("n", "<leader>go", ":GBrowse!<CR>", { silent = true, noremap = true })
			vim.keymap.set("v", "<leader>go", ":GBrowse!<CR>", { silent = true, noremap = true })
			vim.keymap.set("n", "<leader>gr", ":Gread<CR>", { silent = true, noremap = true })
			vim.keymap.set("n", "<leader>gb", ":Git blame<CR>", { silent = true, noremap = true })
			vim.keymap.set("n", "<leader>gp", ":Git push<CR>", { silent = true, noremap = true })
			vim.keymap.set("n", "<leader>gt", ":Git commit -am'wip'<CR>", { silent = true, noremap = true })
			vim.keymap.set("n", "<leader>gv", ":Git commit -v<CR>", { silent = true, noremap = true })
			vim.keymap.set("n", "<leader>gu", ":Git add -u<CR>", { silent = true, noremap = true })
		end,
	},
	"tpope/vim-rhubarb",
	{
		"lewis6991/gitsigns.nvim",
		dependencies = { "nvim-lua/plenary.nvim" },
		tag = "release",
		config = function()
			require("gitsignsconfig")
		end,
	},
	{
		"pwntester/octo.nvim",
		enabled = not use_ghlite,
		dependencies = {
			"nvim-lua/plenary.nvim",
			"ibhagwan/fzf-lua",
			"nvim-tree/nvim-web-devicons",
		},
		cmd = { "Octo", "PRReviews", "PRReviewsAll", "PRReviewCheckout", "PRReviewCleanup" },
		keys = {
			{
				"<leader>gR",
				function()
					require("pr-reviews").pick()
				end,
				desc = "PR review requests",
			},
		},
		config = function()
			require("octo").setup({
				picker = "fzf-lua",
				use_local_fs = false,
				mappings = require("pr-reviews").octo_mappings,
				picker_config = {
					use_emojis = false,
					mappings = {
						open_in_browser = { lhs = "<C-b>", desc = "open issue in browser" },
					},
				},
			})
			require("pr-reviews").setup()
		end,
	},
	{
		"daliusd/ghlite.nvim",
		enabled = use_ghlite,
		dependencies = {
			"lewis6991/async.nvim",
			"ibhagwan/fzf-lua",
		},
		cmd = {
			"PRReviews",
			"PRReviewsAll",
			"PRReviewCurrent",
			"PRReviewCheckout",
			"PRReviewCleanup",
			"GHLitePRSelect",
			"GHLitePRView",
			"GHLitePRLoadComments",
			"GHLitePRAddComment",
			"GHLitePRStartReview",
			"GHLitePRSubmitReview",
			"GHLitePRApprove",
			"GHLitePRRequestChanges",
			"GHLitePRList",
			"GHLitePRCheckout",
			"GHLitePRMerge",
			"GHLitePRDiscardReview",
			"GHLitePRDiff",
			"GHLitePRDiffview",
			"GHLitePRAddPRComment",
			"GHLitePRResolveComment",
			"GHLitePRUnresolveComment",
			"GHLitePRToggleFileViewed",
			"GHLitePRUpdateComment",
			"GHLitePROpenComment",
			"GHLitePRDeleteComment",
			"GHLitePRExportComments",
			"GHLiteCommitView",
		},
		keys = {
			{
				"<leader>gP",
				function()
					require("pr-reviews").review_current()
				end,
				desc = "Review current PR inline",
			},
			{
				"<leader>gR",
				function()
					require("pr-reviews").pick()
				end,
				desc = "PR review requests",
			},
		},
		config = function()
			require("pr-review-ghlite").setup()
			require("pr-reviews").setup()
		end,
	},
	"cedarbaum/fugitive-azure-devops.vim",
}

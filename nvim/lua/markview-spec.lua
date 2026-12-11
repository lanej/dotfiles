return {
	"OXY2DEV/markview.nvim",
	-- Markview manages its own lazy loading; keep Markdown LSP setup independent.
	lazy = false,
	enabled = true,
	init = function()
		-- Keep Blink source registration under our control. Markview still renders prose.
		vim.g.markview_blink_loaded = true
	end,
	dependencies = {
		-- You will not need this if you installed the
		-- parsers manually
		-- Or if the parsers are in your $RUNTIMEPATH
		"nvim-treesitter/nvim-treesitter",
		"nvim-tree/nvim-web-devicons",
	},
	opts = function()
		return require("markview-config")
	end,
}

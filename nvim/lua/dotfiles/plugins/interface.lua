return {
	{ "nvim-tree/nvim-web-devicons", lazy = true },
	{
		"nvim-lualine/lualine.nvim",
		dependencies = {
			"nvim-tree/nvim-web-devicons",
		},
		config = function()
			require("lualine").setup({
				options = {
					icons_enabled = true,
					theme = require("dotfiles-theme").lualine(),
					component_separators = require("dotfiles-theme").lualine_options().component_separators,
					section_separators = require("dotfiles-theme").lualine_options().section_separators,
					disabled_filetypes = {
						statusline = {},
						winbar = {},
					},
					ignore_focus = {},
					always_divide_middle = true,
					globalstatus = false,
					refresh = {
						statusline = 1000,
						tabline = 1000,
						winbar = 1000,
					},
				},
				sections = {
					lualine_a = { "mode" },
					lualine_b = { "branch", "diff" },
					lualine_c = {
						{ "filetype", icon_only = true },
						{ "filename", path = 1 },
					},
					lualine_x = {
						{
							function()
								local conversation = package.loaded["copydesk_conversation"]
								if not conversation then
									return ""
								end
								return (conversation.statusline():gsub("%%", "%%%%"))
							end,
							color = function()
								local conversation = package.loaded["copydesk_conversation"]
								return conversation and conversation.statusline_color() or "DiagnosticInfo"
							end,
						},
						{ "diagnostics", sources = { "nvim_lsp" } },
						{
							require("lsp-status"),
							icon = "",
							ignore_lsp = { "copilot", "GitHub Copilot", "null-ls" },
						},
					},
					lualine_y = {},
					lualine_z = {},
				},
				inactive_sections = {
					lualine_a = {},
					lualine_b = { "branch", "diff" },
					lualine_c = {
						{ "filetype", icon_only = true },
						{ "filename", path = 1 },
					},
					lualine_x = {},
					lualine_y = {},
					lualine_z = {},
				},
			})
		end,
	},
	{
		"folke/noice.nvim",
		branch = "main",
		config = function()
			require("noice").setup({
				-- Blink renders signature help; Noice handles hover documentation.
				lsp = {
					signature = { enabled = false },
				},
				routes = {
					{
						filter = {
							event = "lsp",
							kind = "hover",
							cond = function(message)
								return message.opts.markdown_table == true
							end,
						},
						view = "hover",
						opts = {
							replace = true,
							render = "plain",
							format = { "{message}" },
							win_options = { conceallevel = 0, wrap = false, linebreak = false },
						},
					},
					-- filter write messages "xxxL, xxxB"
					{ filter = { event = "msg_show", find = "%dL" }, opts = { skip = true } },
					-- filter yank messages
					{ filter = { event = "msg_show", find = "%d lines yanked" }, opts = { skip = true } },
					-- filter undo messages
					{ filter = { event = "msg_show", find = "%d change" }, opts = { skip = true } },
					{ filter = { event = "msg_show", find = "%d more line" }, opts = { skip = true } },
					{ filter = { event = "msg_show", find = "%d fewer line" }, opts = { skip = true } },
					{ filter = { event = "msg_show", find = "Already at newest change" }, opts = { skip = true } },
					{ filter = { event = "msg_show", find = "Already at oldest change" }, opts = { skip = true } },
					{
						filter = { event = "msg_show", find = "File changed on disk. Buffer reloaded." },
						opts = { skip = true },
					},
				},
				popupmenu = { enabled = false },
				markdown = {
					highlights = {
						["^Table:%s+.+$"] = "@module",
						["^(Table info)$"] = "@markup.heading",
						["^(Storage info)$"] = "@markup.heading",
					},
				},
				-- cmdline = {
				-- 	format = {
				-- 		conceal = false,
				-- 	},
				-- },
				-- lsp = {
				-- 	override = {
				-- 		["vim.lsp.util.convert_input_to_markdown_lines"] = true,
				-- 		["vim.lsp.util.stylize_markdown"] = true,
				-- 		["cmp.entry.get_documentation"] = true,
				-- 	},
				-- },
				notify = {
					enabled = true,
					timeout_ms = 500,
				},
				presets = { inc_rename = true, lsp_doc_border = true },
				views = {
					-- Keep LSP documentation visually separate from code without changing its content.
					hover = {
						border = { style = "rounded", padding = { 1, 2 } },
						win_options = {
							winhighlight = "NormalFloat:NormalFloat,FloatBorder:FloatBorder",
						},
					},
					cmdline_popup = {
						border = {
							style = "none",
							-- padding = { 2, 3 },
						},
						filter_options = {},
						win_options = {
							winhighlight = "NormalFloat:NormalFloat,FloatBorder:FloatBorder",
						},
					},
				},
			})
			require("markdown-tables").setup_hover()
		end,
		dependencies = {
			"MunifTanjim/nui.nvim",
			{ "rcarriga/nvim-notify", opts = { background_colour = "#000000" } },
			"neovim/nvim-lspconfig",
		},
	},
	{
		"lukas-reineke/indent-blankline.nvim",
		dependencies = "nvim-treesitter/nvim-treesitter",
		main = "ibl",
		---@module "ibl"
		---@type ibl.config
		opts = {},
	},
	{
		"RRethy/vim-illuminate",
		config = function()
			require("illuminate").configure({
				under_cursor = false,
			})
		end,
	},
	{
		"lanej/focus.nvim",
		config = function()
			require("focus").setup({
				autoresize = {
					enable = true,
					width = 0,
					height = 0,
					minwidth = 40,
					minheight = 5,
					equalise_min_cols = 120, -- Use equal splits when terminal >= 120 columns, golden ratio when < 120
				},
				ui = {
					number = false,
					relativenumber = false,
					hybridnumber = false,
					absolutenumber_unfocussed = false,
					cursorline = true,
					cursorcolumn = false,
					colorcolumn = {
						enable = false,
					},
					signcolumn = true,
					winhighlight = false,
				},
			})
		end,
	},
}

return {
	{
		"saghen/blink.cmp",
		-- optional: provides snippets for the snippet source
		dependencies = {
			"rafamadriz/friendly-snippets",
			"xzbdmw/colorful-menu.nvim",
			"mikavilpas/blink-ripgrep.nvim",
			{
				"Kaiser-Yang/blink-cmp-dictionary",
				dependencies = { "nvim-lua/plenary.nvim" },
			},
			{
				"moyiz/blink-emoji.nvim",
			},
		},
		-- use a release tag to download pre-built binaries
		version = "*",
		-- AND/OR build from source, requires nightly: https://rust-lang.github.io/rustup/concepts/channels.html#working-with-nightly-rust
		-- build = 'cargo build --release',
		-- If you use nix, you can build from source using latest nightly rust with:
		-- build = 'nix run .#build-plugin',
		config = function()
			---@module 'blink.cmp'
			---@type blink.cmp.Config
			require("blink.cmp").setup({
				-- Experimental signature help support
				signature = {
					enabled = true,
					window = {
						border = "rounded",
					},
				},
				completion = {
					documentation = {
						auto_show = true,
						auto_show_delay_ms = 100,
						update_delay_ms = 100,
						window = {
							max_width = math.min(64, vim.o.columns),
							border = "rounded",
						},
					},
					list = {
						selection = {
							preselect = false,
							auto_insert = true,
						},
					},
					keyword = {
						range = "full",
					},
					accept = {
						auto_brackets = {
							enabled = true,
							override_brackets_for_filetypes = {
								tex = { "{", "}" },
							},
						},
					},
					menu = {
						draw = {
							treesitter = {
								"lsp",
							},
							columns = { { "kind_icon" }, { "label", gap = 1 }, { "sql_type" }, { "sql_description" } },
							components = {
								kind_icon = {
									text = require("bigquery-completion").icon_text,
									highlight = require("bigquery-completion").icon_highlight,
								},
								label = {
									text = require("bigquery-completion").label_text,
									highlight = require("bigquery-completion").label_highlight,
								},
								sql_type = {
									width = { max = 32 },
									text = require("bigquery-completion").type_text,
									highlight = require("bigquery-completion").type_highlight,
								},
								sql_description = {
									width = { max = 60 },
									text = require("bigquery-completion").description_text,
									highlight = "BlinkCmpLabelDescription",
								},
								source = {
									text = function(ctx)
										local tokens = require("dotfiles-theme").tokens()
										local map = {
											["lazydev"] = "[" .. tokens["symbol.completion.source.lazy"] .. "]",
											["lsp"] = "[" .. tokens["symbol.completion.source.language_server"] .. "]",
											["path"] = "[" .. tokens["symbol.file.directory"] .. "]",
											["snippets"] = "[" .. tokens["symbol.completion.source.snippet"] .. "]",
											["ripgrep"] = "[" .. tokens["symbol.search"] .. "]",
											["buffer"] = "[" .. tokens["symbol.completion.source.buffer"] .. "]",
											["emoji"] = "[]",
										}

										-- return the override or the item source
										return map[ctx.item.source_id] or ctx.item.source_name
									end,
									highlight = "BlinkCmpSource",
								},
							},
						},
					},
				},
				-- 'default' for mappings similar to built-in completion
				-- 'super-tab' for mappings similar to vscode (tab to accept, arrow keys to navigate)
				-- 'enter' for mappings similar to 'super-tab' but with 'enter' to accept
				-- See the full "keymap" documentation for information on defining your own keymap.
				cmdline = {
					keymap = {
						-- recommended, as the default keymap will only show and select the next item
						["<Tab>"] = { "show", "accept" },
					},
					completion = {
						menu = {
							auto_show = true,
						},
					},
				},
				keymap = {
					preset = "enter",
				},
				appearance = {
					-- Sets the fallback highlight groups to nvim-cmp's highlight groups
					-- Useful for when your theme doesn't support blink.cmp
					-- Will be removed in a future release
					use_nvim_cmp_as_default = true,
					-- Set to 'mono' for 'Nerd Font Mono' or 'normal' for 'Nerd Font'
					-- Adjusts spacing to ensure icons are aligned
					nerd_font_variant = "mono",
				},

				-- Default list of enabled providers defined so that you can extend it
				-- elsewhere in your config, without redefining it, due to `opts_extend`
				sources = {
					default = {
						"lazydev",
						"lsp",
						"dictionary",
						"emoji",
						"path",
						"snippets",
						"buffer",
					},
					providers = {
						lazydev = {
							name = "LazyDev",
							module = "lazydev.integrations.blink",
							score_offset = 100,
							fallbacks = { "lsp" },
						},
						lsp = {
							score_offset = 99,
						},
						buffer = {
							opts = {
								-- or (recommended) filter to only "normal" buffers
								get_bufnrs = function()
									return vim.tbl_filter(function(bufnr)
										return vim.bo[bufnr].buftype == ""
									end, vim.api.nvim_list_bufs())
								end,
							},
						},
						dictionary = {
							module = "blink-cmp-dictionary",
							name = "Dict",
							-- Make sure this is at least 2.
							-- 3 is recommended
							min_keyword_length = 5,
							opts = {
								-- options for blink-cmp-dictionary
							},
						},
						emoji = {
							module = "blink-emoji",
							name = "Emoji",
							score_offset = 15,
							opts = {
								insert = true,
							},
						},
						ripgrep = {
							module = "blink-ripgrep",
							name = "Ripgrep",
							-- the options below are optional, some default values are shown
							---@module "blink-ripgrep"
							---@type blink-ripgrep.Options
							opts = {
								prefix_min_len = 7,
								context_size = 5,
								max_filesize = "4K",
							},
						},
					},
				},
			})
		end,
		opts_extend = { "sources.default" },
	},
}

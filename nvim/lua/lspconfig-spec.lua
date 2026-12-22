-- Language server defaults, overrides, and activation.
local bqls = vim.fn.expand("~/.local/bin/bqls")
return {
	"neovim/nvim-lspconfig",
	dependencies = {
		"saghen/blink.cmp",
		"nvim-tree/nvim-web-devicons",
		"Decodetalkers/csharpls-extended-lsp.nvim",
		"williamboman/mason-lspconfig.nvim",
	},
	opts = {
		servers = {
			lua_ls = {
				settings = {
					Lua = {
						hint = {
							enable = true,
							enableType = true,
							enableFunction = true,
						},
					},
				},
				capabilities = {
					textDocument = {
						semanticTokens = {
							full = false,
							delta = false,
						},
					},
				},
			},
			csharp_ls = {
				capabilities = {
					textDocument = {
						semanticTokens = {
							full = false,
							delta = false,
						},
					},
				},
				settings = {
					csharp = {
						enableRoslynAnalyzers = true,
						enableEditorConfigSupport = true,
						enableMsBuildLoadProjectsOnDemand = true,
						enableImportCompletion = true,
						enableFormatOnType = true,
						enableFormatOnSave = true,
					},
				},
			},
			ts_ls = {
				settings = {
					completions = {
						completeFunctionCalls = true,
					},
					typescript = {
						inlayHints = {
							includeInlayParameterNameHints = "all",
							includeInlayParameterNameHintsWhenArgumentMatchesName = false,
							includeInlayFunctionParameterTypeHints = true,
							includeInlayVariableTypeHints = true,
							includeInlayVariableTypeHintsWhenTypeMatchesName = false,
							includeInlayPropertyDeclarationTypeHints = true,
							includeInlayFunctionLikeReturnTypeHints = true,
							includeInlayEnumMemberValueHints = true,
						},
					},
					javascript = {
						inlayHints = {
							includeInlayParameterNameHints = "all",
							includeInlayParameterNameHintsWhenArgumentMatchesName = false,
							includeInlayFunctionParameterTypeHints = true,
							includeInlayVariableTypeHints = true,
							includeInlayVariableTypeHintsWhenTypeMatchesName = false,
							includeInlayPropertyDeclarationTypeHints = true,
							includeInlayFunctionLikeReturnTypeHints = true,
							includeInlayEnumMemberValueHints = true,
						},
					},
				},
				capabilities = {
					textDocument = {
						semanticTokens = {
							full = false,
							delta = false,
						},
					},
				},
			},
			gopls = {
				settings = { gopls = { semanticTokens = true } },
				hints = {
					rangeVariableTypes = true,
					parameterNames = true,
					constantValues = true,
					assignVariableTypes = true,
					compositeLiteralFields = true,
					compositeLiteralTypes = true,
					functionTypeParameters = true,
				},
			},
			ruby_lsp = {
				cmd = { "bundle", "exec", "ruby-lsp" },
			},
			bqls = {
				-- Prefer the patched fork; use Mason on hosts without it.
				cmd = { vim.fn.executable(bqls) == 1 and bqls or "bqls" },
				filetypes = { "sql.bigquery" },
				on_init = function(client)
					-- Keep the compact SQLFluff layout for all formatting entrypoints.
					client.server_capabilities.documentFormattingProvider = false
					client.server_capabilities.documentRangeFormattingProvider = false
				end,
			},
			jsonls = {
				settings = {
					json = {
						format = {
							enable = true,
						},
					},
					validate = { enable = true },
				},
			},
			taplo = require("dotfiles-config-lsp"),
			marksman = {},
			mdx_analyzer = {
				before_init = function(_, config)
					local typescript = config.init_options.typescript
					if typescript.tsdk and typescript.tsdk ~= "" then
						return
					end
					local sdk = require("lspconfig.util").get_typescript_server_path(config.root_dir)
					if sdk == "" then
						-- MDX requires an SDK even in projects without a TypeScript dependency.
						sdk = vim.fs.joinpath(
							require("mason.settings").current.install_root_dir,
							"packages/typescript-language-server/node_modules/typescript/lib"
						)
					end
					typescript.tsdk = sdk
				end,
			},
			pylsp = { on_attach = require("python-imports") },
			html = {},
			yamlls = {},
			bashls = {
				filetypes = { "sh", "zsh", "bash" },
			},
			zls = {},
			rust_analyzer = {},
			tinymist = {},
			texlab = {},
			lemminx = {
				-- XML Language Server
				init_options = {
					settings = {
						xml = {
							format = {
								enabled = true,
								splitAttributes = false,
								joinCDATALines = false,
								joinCommentLines = false,
								joinContentLines = false,
								spaceBeforeEmptyCloseTag = true,
								preservedNewlines = 1,
							},
							completion = {
								autoCloseTags = true,
							},
							validation = {
								enabled = true,
							},
							symbols = {
								enabled = true,
							},
						},
					},
				},
			},
		},
		opts = {
			inlay_hints = { enabled = true },
		},
	},
	config = function(_, opts)
		require("lsp") -- NOTE: this is requried to get keybinds for fallback registration
		for server, config in pairs(opts.servers) do
			-- passing config.capabilities to blink.cmp merges with the capabilities in your
			-- `opts[server].capabilities, if you've defined it
			config.capabilities = require("blink.cmp").get_lsp_capabilities(config.capabilities)
			vim.lsp.config(server, config)
			local cmd = vim.lsp.config[server].cmd
			if cmd then
				vim.lsp.config(server, { cmd = require("lsp-status-state").wrap_cmd(cmd) })
			end

			vim.lsp.enable(server)
		end

		require("csharpls_extended").buf_read_cmd_bind()
	end,
}

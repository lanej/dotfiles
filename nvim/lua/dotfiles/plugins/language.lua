return {
	{
		"rachartier/tiny-inline-diagnostic.nvim",
		event = "VeryLazy", -- Or `LspAttach`
		priority = 1000, -- needs to be loaded in first
		opts = { preset = "powerline" },
		config = function(opts)
			require("tiny-inline-diagnostic").setup(opts)
			vim.diagnostic.config({ virtual_text = false })
		end,
	},
	{
		"glepnir/lspsaga.nvim",
		branch = "main",
		dependencies = { "neovim/nvim-lspconfig" },
		config = function()
			require("lspsagaconfig")
		end,
	},
	{
		"williamboman/mason.nvim",
		config = function()
			require("mason").setup({ PATH = "append" })
		end,
	},
	{
		"williamboman/mason-lspconfig.nvim",
		dependencies = { "williamboman/mason.nvim" },
		config = function()
			require("mason-lspconfig").setup({
				-- automatic_installation only auto-installs servers set up via the old
				-- require('lspconfig')[server].setup() API; this config uses the native
				-- vim.lsp.config()/vim.lsp.enable() API instead, so it never fires there.
				-- List servers explicitly to keep them installed by Mason.
				ensure_installed = {
					"marksman",
					"lua_ls",
					"ts_ls",
					"gopls",
					"bqls",
					"jsonls",
					"taplo",
					"pylsp",
					"html",
					"yamlls",
					"bashls",
					"zls",
					"tinymist",
					"texlab",
					"lemminx",
				},
			})
		end,
	},
	require("lspconfig-spec"),
	{
		"smjonas/inc-rename.nvim",
		config = function()
			require("inc_rename").setup({})
			vim.keymap.set({ "n", "v" }, "<leader>ri", ":IncRename ", {
				noremap = true,
				silent = true,
			})
			vim.keymap.set({ "n", "v" }, "<leader>rn", ":IncRename ", {
				noremap = true,
				silent = true,
			})
		end,
	},
	{
		"folke/lazydev.nvim",
		ft = "lua", -- only load on lua files
		opts = {
			library = {
				-- See the configuration section for more details
				-- Load luvit types when the `vim.uv` word is found
				{ path = "${3rd}/luv/library", words = { "vim%.uv" } },
			},
		},
	},
	{
		"chrisgrieser/nvim-lsp-endhints",
		event = "LspAttach",
		opts = function()
			local tokens = require("dotfiles-theme").tokens()
			return {
				icons = {
					type = tokens["symbol.annotation.type"] .. " ",
					parameter = tokens["symbol.annotation.parameter"] .. " ",
					offspec = tokens["symbol.annotation.nonstandard"] .. " ", -- hint kind not defined in official LSP spec
					unknown = tokens["symbol.annotation.unspecified"] .. " ", -- hint kind is nil
				},
				label = {
					truncateAtChars = 20,
					padding = 1,
					marginLeft = 0,
					sameKindSeparator = ", ",
				},
				extmark = {
					priority = 50,
				},
				autoEnableHints = true,
			}
		end,
	},
	{
		"nvim-java/nvim-java",
		ft = "java",
		enabled = function()
			if vim.fn.executable("javac") ~= 1 then
				return false
			end
			-- macOS ships a javac stub even when no JDK is installed.
			vim.fn.system({ "javac", "-version" })
			return vim.v.shell_error == 0
		end,
		config = function()
			require("java").setup({
				spring_boot_tools = { enable = false },
			})
			vim.lsp.enable("jdtls")
		end,
	},
}

return {
	{
		"stevearc/conform.nvim",
		config = function()
			require("conform").setup({
				format_on_save = function(buf)
					local ft = vim.bo[buf].filetype
					if ft == "sql" or ft == "sql.bigquery" then
						return { timeout_ms = 5000, lsp_format = "never" }
					end
				end,
				formatters_by_ft = {
					lua = { "stylua" },
					-- Conform will run multiple formatters sequentially
					python = { "isort", "black", timeout_ms = 5000 },
					-- You can customize some of the format options for the filetype (:help conform.format)
					rust = { "rustfmt", lsp_format = "fallback" },
					sh = { "shfmt" },
					go = { "gofmt", "goimports", "gci", "golangci-lint" },
					-- Conform will run the first available formatter
					ruby = {
						"prettierd",
						"prettier",
						"rufo",
						"rubyfmt",
						"rubocop",
						"solargraph",
						timeout_ms = 7000,
						stop_after_first = true,
						lsp_format = "prefer",
					},
					javascript = { "prettierd", "prettier", stop_after_first = true },
					typescript = { "prettierd", "prettier", stop_after_first = true },
					typescriptreact = { "prettierd", "prettier", stop_after_first = true },
					sql = { "sql_formatter" },
					["sql.bigquery"] = { "bigquery_sql", timeout_ms = 5000 },
				},
				log_level = vim.log.levels.DEBUG,
				formatters = {
					bigquery_sql = {
						command = "sql-format-bigquery",
						stdin = true,
						args = function(_, ctx)
							local settings, warning = require("bigquery").project_formatter_config(ctx.buf)
							if warning then
								error(warning)
							end
							return { "--config", vim.json.encode(settings), "--stdin-filename", "$FILENAME" }
						end,
					},
					sql_formatter = {
						args = function(_, ctx)
							local settings, _, warning = require("bigquery").formatter_config(ctx.buf)
							if warning then
								error(warning)
							end
							return { "--config", vim.json.encode(settings) }
						end,
					},
					rubocop = {
						command = "rubocop",
						inherit = false,
						stdin = false,
						args = { "-A", "-f", "quiet", "$FILENAME" },
					},
				},
			})

			vim.keymap.set("n", "<leader>bf", function()
				require("conform").format()
			end, {
				noremap = false,
				silent = true,
			})
			vim.api.nvim_create_autocmd("BufWritePre", {
				pattern = { "*.ts", "*.rs", "*.py", "*.lua", "*.js", "*.sh", "*.go" },
				callback = function()
					require("conform").format({ timeout_ms = 500, lsp_format = "fallback" })
				end,
			})
		end,
	},
}

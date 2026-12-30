local M = {}

function M.register(config_dir)
	-- MDX: custom parser combining Markdown + JSX (not in nvim-treesitter built-in list).
	-- Registered on TSUpdate because install/update reloads the parser table, dropping
	-- entries added directly.
	vim.api.nvim_create_autocmd("User", {
		pattern = "TSUpdate",
		callback = function()
			local parsers = require("nvim-treesitter.parsers")
			parsers.bnf = {
				install_info = {
					path = config_dir .. "/grammars/bnf",
					generate = true,
					generate_from_json = false,
					queries = "queries",
				},
			}
			parsers.mdx = {
				install_info = {
					url = "https://github.com/srazzak/tree-sitter-mdx",
					branch = "main",
				},
			}
			parsers.sql_bigquery = {
				install_info = {
					url = "https://github.com/lanej/tree-sitter-sql-bigquery",
					branch = "main",
					revision = "7108977efc3651947faf3e989530f4b0a973339c",
					queries = "queries",
				},
			}
		end,
	})
end

return M

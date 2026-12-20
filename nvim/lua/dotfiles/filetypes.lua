local function settings(filetype, options)
	vim.api.nvim_create_autocmd("FileType", {
		group = vim.api.nvim_create_augroup("filetype_" .. filetype, { clear = true }),
		pattern = filetype,
		command = "setlocal " .. options,
	})
end

return function()
	local group = vim.api.nvim_create_augroup("DotfilesFiletypes", { clear = true })
	require("zellij-scrollback").register_filetype()

	-- Custom filetypes, including YAML-based LookML dashboards.
	vim.filetype.add({
		extension = {
			jsonl = "json",
			mdx = "mdx",
		},
		pattern = {
			[".*%.dashboard%.lookml"] = "yaml",
		},
	})

	settings("gitcommit", "colorcolumn=73 tabstop=2 spell wrap")
	settings("go", "shiftwidth=2 expandtab nospell")
	settings("lua", "colorcolumn=122 nospell")
	settings("mdx", "spell wrap linebreak")
	settings("norg", "spell")
	settings("perl", "tabstop=8 shiftwidth=8 noexpandtab nolist")
	settings("python", "tabstop=4 shiftwidth=4")
	settings("typespec", "spell nowrap conceallevel=1")
	settings("typst", "spell wrap linebreak")
	settings("vim", "nospell")

	-- XML folding
	vim.api.nvim_create_autocmd("FileType", {
		group = group,
		pattern = { "xml" },
		callback = function()
			vim.opt_local.foldmethod = "expr"
			vim.opt_local.foldexpr = "nvim_treesitter#foldexpr()"
			vim.opt_local.foldenable = false -- Start with folds open
		end,
	})

	vim.api.nvim_create_augroup("filetype_typescript", { clear = true })
	vim.api.nvim_create_autocmd("FileType", {
		group = "filetype_typescript",
		pattern = { "typescript", "typescriptreact" },
		command = "setlocal spell wrap",
	})

	vim.api.nvim_create_augroup("filetype_ruby", { clear = true })
	vim.api.nvim_create_autocmd("FileType", {
		group = "filetype_ruby",
		pattern = "ruby",
		callback = function()
			vim.keymap.set("n", "<leader>tn", ":TestLast -n<CR>", { noremap = true, silent = true, buffer = true })
			vim.keymap.set(
				"n",
				"<leader>tq",
				":TestLast --fail-fast<CR>",
				{ noremap = true, silent = true, buffer = true }
			)
			vim.keymap.set(
				"n",
				"<leader>to",
				":TestLast --only-failures<CR>",
				{ noremap = true, silent = true, buffer = true }
			)
			vim.keymap.set("n", "<leader>tv", function()
				vim.env.VCR_RECORD = "all"
				vim.cmd("TestLast")
				vim.env.VCR_RECORD = nil
			end, { noremap = true, silent = true, buffer = true })
		end,
	})

	-- Disable folding for git files
	vim.api.nvim_create_autocmd("FileType", {
		group = group,
		pattern = "git",
		command = "set nofoldenable",
	})

	vim.api.nvim_create_autocmd("FileType", {
		group = group,
		pattern = "rust",
		command = "setlocal makeprg=cargo\\ run colorcolumn=100",
	})

	vim.api.nvim_create_augroup("filetype_javascript", { clear = true })
	vim.api.nvim_create_autocmd({ "BufNewFile", "BufRead" }, {
		group = "filetype_javascript",
		pattern = { ".eslintrc", ".jsonl" },
		command = "set filetype=json",
	})

	vim.api.nvim_create_augroup("filetype_sh", { clear = true })
	vim.api.nvim_create_autocmd({ "BufNewFile", "BufRead" }, {
		group = "filetype_sh",
		pattern = ".alias",
		command = "set filetype=sh",
	})
	vim.api.nvim_create_autocmd("FileType", {
		group = "filetype_sh",
		pattern = "sh",
		command = "setlocal noexpandtab nospell",
	})
	vim.api.nvim_create_autocmd({ "BufNewFile", "BufRead" }, {
		group = "filetype_typst",
		pattern = "*.typ",
		command = "set filetype=typst",
	})
end

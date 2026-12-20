return function()
	local group = vim.api.nvim_create_augroup("DotfilesEnvironment", { clear = true })
	-- Source environment on directory change
	function _G.SourceEnvOnDirChange()
		if vim.tbl_contains(vim.tbl_keys(vim.v.event), "cwd") then
			local sources = _G.SourceEnv()
			if sources then
				require("noice").notify("reloaded env", "debug")
			end
		end
	end

	vim.g.dotenv_files = { ".env", ".env-build", ".env-runtime", ".env-override", ".env-secrets" }

	-- Load all vim.g.dotenv_files in the current directory if present
	function _G.SourceEnv()
		local loaded = {}
		for _, file in ipairs(vim.g.dotenv_files) do
			if vim.fn.filereadable(file) == 1 then
				table.insert(loaded, file)
				vim.cmd("silent! Dotenv " .. file)
			end
		end
		return loaded
	end

	vim.keymap.set("n", "<leader>se", ":lua SourceEnv()<CR>", { noremap = true, silent = true })

	-- Print environment variables
	function _G.Env()
		local evars = vim.fn.environ()
		for _, var in ipairs(vim.fn.sort(vim.tbl_keys(evars))) do
			print(var .. "=" .. evars[var])
		end
	end

	vim.keymap.set("n", "<leader>ee", ":e .env<CR>", { noremap = true, silent = true })
	vim.keymap.set("n", "<leader>eo", ":e .env-override<CR>", { noremap = true, silent = true })
	vim.keymap.set("n", "<leader>el", ":e!<CR>", { noremap = true, silent = true })

	-- Source environment on directory change
	vim.api.nvim_create_autocmd("DirChanged", {
		group = group,
		pattern = "*",
		callback = function()
			_G.SourceEnvOnDirChange()
		end,
	})

	-- Source environment on Vim enter
	vim.api.nvim_create_autocmd("VimEnter", {
		group = group,
		pattern = "*",
		callback = function()
			_G.SourceEnv()
		end,
	})
end

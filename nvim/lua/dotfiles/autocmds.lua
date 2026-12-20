return function()
	local group = vim.api.nvim_create_augroup("DotfilesEditor", { clear = true })
	vim.api.nvim_create_autocmd("VimEnter", {
		group = group,
		once = true,
		callback = function()
			vim.opt.titleold = ""
		end,
	})

	-- equalalways: conditionally set based on focus.nvim availability
	vim.api.nvim_create_autocmd("VimEnter", {
		group = group,
		callback = function()
			local has_focus = pcall(require, "focus")
			vim.opt.equalalways = not has_focus
		end,
	})

	-- Redraw the screen when gaining focus
	vim.api.nvim_create_autocmd("FocusGained", {
		group = group,
		pattern = "*",
		command = "redraw!",
	})

	-- Check if the file has been changed outside of Vim when gaining focus or entering a buffer
	vim.api.nvim_create_autocmd({ "FocusGained", "BufEnter" }, {
		group = group,
		pattern = "*",
		command = "checktime",
	})

	-- Terminal settings
	vim.api.nvim_create_augroup("filetype_terminal", { clear = true })
	vim.api.nvim_create_autocmd("TermEnter", {
		group = "filetype_terminal",
		pattern = "*",
		command = "setlocal nospell nonumber wrap",
	})
	if vim.fn.exists("+termguicolors") == 1 then
		vim.api.nvim_create_autocmd({ "TermEnter", "TermOpen" }, {
			group = "filetype_terminal",
			pattern = "*",
			command = "set termguicolors",
		})
	end

	-- Create parent directories on write
	vim.api.nvim_create_augroup("BWCCreateDir", { clear = true })
	vim.api.nvim_create_autocmd("BufWritePre", {
		group = "BWCCreateDir",
		pattern = "*",
		callback = function()
			local file = vim.fn.expand("<afile>")
			local buf = vim.fn.expand("<abuf>")
			if vim.fn.empty(vim.fn.getbufvar(buf, "&buftype")) == 1 and not string.match(file, "^%w+:") then
				local dir = vim.fn.fnamemodify(file, ":h")
				if vim.fn.isdirectory(dir) == 0 then
					vim.fn.mkdir(dir, "p")
				end
			end
		end,
	})
end

return function()
	local group = vim.api.nvim_create_augroup("DotfilesEditor", { clear = true })
	vim.api.nvim_create_autocmd("VimEnter", {
		group = group,
		once = true,
		callback = function()
			vim.opt.titleold = ""
			vim.opt.equalalways = not pcall(require, "focus")
		end,
	})
	vim.api.nvim_create_autocmd("FocusGained", { group = group, command = "redraw!" })
	vim.api.nvim_create_autocmd({ "FocusGained", "BufEnter" }, { group = group, command = "checktime" })
	vim.api.nvim_create_autocmd("TermEnter", { group = group, command = "setlocal nospell nonumber wrap" })
	vim.api.nvim_create_autocmd("BufWritePre", {
		group = group,
		desc = "Create missing parent directories for local files",
		callback = function(event)
			if vim.bo[event.buf].buftype ~= "" or event.match:match("^%a[%w+.-]*:") then
				return
			end
			local dir = vim.fs.dirname(event.match)
			if dir and vim.fn.isdirectory(dir) == 0 then
				vim.fn.mkdir(dir, "p")
			end
		end,
	})
end

return function()
	local group = vim.api.nvim_create_augroup("DotfilesClipboard", { clear = true })
	local zellij_clipboard = require("zellij-clipboard").setup()
	vim.keymap.set({ "n", "v" }, "<leader>y", '"+y', { silent = true })
	vim.keymap.set("n", "<leader>yy", '"+yy', { silent = true })
	vim.keymap.set("n", "<leader>Y", '"+yg_', { silent = true })
	vim.keymap.set({ "n", "v" }, "<leader>p", '"+p', { silent = true })
	vim.keymap.set({ "n", "v" }, "<leader>P", '"+P', { silent = true })

	-- Strip trailing newlines from clipboard register after every yank
	vim.api.nvim_create_autocmd("TextYankPost", {
		group = group,
		callback = function()
			if zellij_clipboard then
				return
			end
			local reg = vim.v.event.regname
			if reg == "+" or reg == "*" then
				local text = vim.fn.getreg(reg)
				local stripped = text:gsub("\n+$", "")
				if stripped ~= text then
					vim.fn.setreg(reg, stripped)
				end
			end
		end,
	})

	-- Yank current file path (full absolute path to clipboard)
	vim.keymap.set("n", "yd", function()
		local path = vim.fn.expand("%:p")
		vim.fn.setreg("+", path)
		vim.notify("Copied: " .. path)
	end, { desc = "Copy file path" })

	vim.keymap.set("v", "yd", function()
		local start_line = vim.fn.line("v")
		local end_line = vim.fn.line(".")
		if start_line > end_line then
			start_line, end_line = end_line, start_line
		end
		local path = vim.fn.expand("%:p")
		local text = (start_line == end_line) and string.format("%s:%d", path, start_line)
			or string.format("%s:%d-%d", path, start_line, end_line)
		vim.fn.setreg("+", text)
		vim.notify("Copied: " .. text)
		vim.api.nvim_feedkeys(vim.api.nvim_replace_termcodes("<Esc>", true, false, true), "n", true)
	end, { desc = "Copy file path with range" })

	return zellij_clipboard
end

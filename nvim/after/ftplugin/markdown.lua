vim.bo.tabstop = 2
vim.bo.shiftwidth = 2
vim.wo.spell = true
-- Snacks conceals the TeX source behind inline equations.
vim.wo.conceallevel = 2
vim.b.undo_ftplugin = (vim.b.undo_ftplugin and vim.b.undo_ftplugin .. " | " or "")
	.. "setlocal tabstop< shiftwidth< spell< conceallevel<"

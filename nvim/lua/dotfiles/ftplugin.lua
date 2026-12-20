local M = {}

-- Preserve the undo commands supplied by Neovim and earlier plugins.
function M.undo(command)
	local previous = vim.b.undo_ftplugin
	vim.b.undo_ftplugin = previous and previous .. "|" .. command or command
end

function M.set(options)
	local reset = {}
	for name, value in pairs(options) do
		vim.opt_local[name] = value
		-- Empty local makeprg inherits future changes to the global build command.
		table.insert(reset, name .. (name == "makeprg" and "=" or "<"))
	end
	M.undo("setlocal " .. table.concat(reset, " "))
end

return M

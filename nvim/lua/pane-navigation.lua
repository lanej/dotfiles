local M = {}
local directions = { h = "left", j = "down", k = "up", l = "right", p = "previous" }

function M.new(client, notify)
	local backend = {}
	function backend:navigate(direction, complete)
		client:move_focus(directions[direction], function(err)
			if err then
				notify(err)
			end
			if complete then
				complete(err or "ok")
			end
		end)
		return self
	end
	return backend
end

function M.setup()
	local options = { auto_save = "current", disable_on_zoom = false }
	if vim.env.ZELLIJ and vim.env.ZELLIJ_PANE_ID then
		local client, error = require("zellij").current()
		if client then
			options.mux = M.new(client, function(message)
				vim.notify(message, vim.log.levels.WARN)
			end)
			vim.api.nvim_create_autocmd("VimLeavePre", {
				once = true,
				callback = function()
					client:close()
				end,
			})
		else
			options.mux = require("Navigator.mux.vi"):new()
			vim.notify(error, vim.log.levels.WARN)
		end
	end
	require("Navigator").setup(options)
	for key, direction in pairs({ h = "Left", j = "Down", k = "Up", l = "Right" }) do
		vim.keymap.set({ "i", "n", "x" }, "<C-" .. key .. ">", "<Cmd>Navigator" .. direction .. "<cr>", {
			noremap = true,
			silent = true,
		})
	end
end

return M

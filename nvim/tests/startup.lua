-- From the checkout: nvim --headless -u NONE -i NONE -l nvim/tests/startup.lua
local root = vim.fn.getcwd() .. "/nvim"
vim.opt.runtimepath:prepend(root)
vim.env.MYVIMRC = root .. "/init.lua"

-- Exercise editor setup without cloning plugins or loading machine overrides.
vim.g.lazy_did_setup = true
package.loaded["local"] = {}
package.loaded["zellij-clipboard"] = {
	setup = function()
		return false
	end,
}
vim.cmd.source(vim.env.MYVIMRC)

local editor = vim.api.nvim_get_current_win()
vim.cmd.vnew()
local sidebar = vim.api.nvim_get_current_win()
require("beads.ui").window(sidebar)
local highlights = vim.wo[sidebar].winhighlight
vim.api.nvim_set_current_win(editor)
assert(vim.wo[sidebar].winhighlight == highlights, "Leaving Beads replaced sidebar highlights")
vim.api.nvim_set_current_win(sidebar)
assert(vim.wo[sidebar].winhighlight == highlights, "Entering Beads cleared sidebar highlights")
vim.cmd.close()

-- Simulate a saved module edit and reload through the user's normal mapping.
local updated = false
local original = require("dotfiles.options")
package.preload["dotfiles.options"] = function()
	return function()
		original()
		updated = true
	end
end
vim.cmd.normal("evr")
assert(updated, "evr reused the previous editor options")

vim.cmd("setfiletype ruby")
assert(vim.fn.maparg(",tn", "n") == ":TestLast -n<CR>", "Missing Ruby test mapping after reload")
vim.cmd.enew()
assert(vim.fn.maparg(",tn", "n") == "", "Ruby mapping leaked into another buffer")

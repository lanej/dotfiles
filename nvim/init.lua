vim.g.mapleader = ","

require("file-opener").setup()
require("rust-return-position")
require("documentation").setup()

-- Re-read editor settings on :source $MYVIMRC (evr). Lazy owns plugin loading.
local function configure(module)
	package.loaded[module] = nil
	return require(module)()
end

configure("dotfiles.options")
configure("dotfiles.keymaps")
local zellij_clipboard = configure("dotfiles.clipboard")
configure("dotfiles.markdown")
configure("dotfiles.autocmds")
configure("dotfiles.environment")
configure("dotfiles.filetypes")
configure("dotfiles.legacy")

-- Machine-specific overrides run before plugins read their settings.
pcall(require, "local")
if not vim.g.lazy_did_setup then
	require("dotfiles.plugins")(zellij_clipboard)
end
vim.cmd("set secure")

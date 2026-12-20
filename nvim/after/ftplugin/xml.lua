require("dotfiles.ftplugin").set({
	foldmethod = "expr",
	foldexpr = "v:lua.vim.treesitter.foldexpr()",
	foldenable = false,
})

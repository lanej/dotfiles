return function(zellij_clipboard)
	-- NOTE: this is the autoloader for lazy.nvim
	-- TODO: checksum verification
	local lazypath = vim.fn.stdpath("data") .. "/lazy/lazy.nvim"
	if not (vim.uv or vim.loop).fs_stat(lazypath) then
		vim.fn.system({
			"git",
			"clone",
			"--filter=blob:none",
			"https://github.com/folke/lazy.nvim.git",
			"--branch=stable", -- latest stable release
			lazypath,
		})
	end
	vim.opt.rtp:prepend(lazypath)

	require("dotfiles-theme").setup()

	require("lazy").setup({
		require("dotfiles.plugins.completion"),
		require("dotfiles.plugins.language"),
		require("dotfiles.plugins.syntax"),
		require("dotfiles.plugins.editing"),
		require("dotfiles.plugins.navigation"),
		require("dotfiles.plugins.interface"),
		require("dotfiles.plugins.documents"),
		require("dotfiles.plugins.git"),
		require("dotfiles.plugins.tools"),
		require("dotfiles.plugins.formatting"),
		require("dotfiles.plugins.smartyank")(zellij_clipboard),
	}, {
		-- Bootstrap installs pinned plugins without rewriting the checked-in lockfile.
		lockfile = vim.env.DOTFILES_NVIM_BOOTSTRAP_LOCK,
	})

	vim.keymap.set("n", "<leader>vpu", ":Lazy update<CR>", { silent = true, noremap = true })
	vim.keymap.set("n", "<leader>vpi", ":Lazy home<CR>", { silent = true, noremap = true })
	vim.keymap.set("n", "<leader>vpc", ":Lazy clean<CR>", { silent = true, noremap = true })
end

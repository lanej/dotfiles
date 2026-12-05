-- Load the locked plugin with the production configuration after the review
-- buffer and Tree-sitter highlighter are ready. No replacement renderers.
assert(vim.env.THEME_MARKVIEW_PLUGIN, "missing Markview plugin directory")
vim.opt.runtimepath:prepend(vim.env.THEME_MARKVIEW_PLUGIN)
vim.api.nvim_create_autocmd("VimEnter", {
	once = true,
	callback = function()
		require("markview").setup(require("markview-config"))
		vim.cmd.runtime("plugin/markview.lua")
		require("markview.commands").attach()
		require("markview.commands").hybridDisable()
		require("markview.commands").render()
		local ns = vim.api.nvim_get_namespaces()["markview/markdown"]
		assert(ns and #vim.api.nvim_buf_get_extmarks(0, ns, 0, -1, {}) > 0, "Markview did not render")
		if vim.env.THEME_MARKVIEW_READY then
			vim.fn.writefile({ "rendered" }, vim.env.THEME_MARKVIEW_READY)
		end
		vim.cmd.redraw()
	end,
})

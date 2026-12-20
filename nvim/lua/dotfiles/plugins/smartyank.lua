return function(zellij_clipboard)
	return {
		"ibhagwan/smartyank.nvim",
		config = function()
			require("smartyank").setup({
				highlight = {
					enabled = true, -- highlight yanked text
					higroup = "IncSearch", -- highlight group of yanked text
					timeout = 2000, -- timeout for clearing the highlight
				},
				tmux = {
					enabled = not zellij_clipboard,
					cmd = { "tmux", "set-buffer", "-w" },
				},
				clipboard = { enabled = not zellij_clipboard },
				osc52 = {
					enabled = not zellij_clipboard,
					ssh_only = true, -- OSC52 yank also in local sessions
					silent = true, -- false to disable the "n chars copied" echo
				},
			})
		end,
	}
end

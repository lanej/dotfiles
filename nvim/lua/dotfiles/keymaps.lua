return function()
	-- Search
	vim.keymap.set("n", "<C-\\>", ":nohls<CR>", { silent = true })
	vim.keymap.set("i", "<C-\\>", "<C-O>:nohls<CR>", { silent = true })
	vim.keymap.set("n", "*", "*``", { silent = true })

	-- Configuration
	vim.keymap.set("n", "ev", ":e $MYVIMRC<CR>", { silent = true })
	vim.keymap.set("n", "evr", ":source $MYVIMRC<CR>", { silent = true })

	-- Tabs and buffers
	vim.keymap.set("n", "tt", ":tablast<CR>", { silent = true })
	vim.keymap.set("n", "te", ":tabedit<Space>", { silent = true })
	vim.keymap.set("n", "tn", ":tabnext<CR>", { silent = true })
	vim.keymap.set("n", "tp", ":tabprev<CR>", { silent = true })
	vim.keymap.set("n", "tc", ":tabnew<CR>", { silent = true })
	vim.keymap.set("n", "tm", ":tabm<Space>", { silent = true })
	vim.keymap.set("n", "tx", ":tabclose<CR>", { silent = true })
	for tab = 1, 6 do
		vim.keymap.set("n", "t" .. tab, tab .. "gt<CR>", { silent = true })
	end
	vim.keymap.set("n", "fbk", ":bd!<CR>", { silent = true })
	vim.keymap.set("n", "fak", ":%bd!|e#<CR>", { silent = true })
	vim.keymap.set("n", "<leader>bo", ":bp<CR>", { silent = true })
	vim.keymap.set("n", "<leader>bi", ":bn<CR>", { silent = true })

	vim.keymap.set("n", "<leader>w", ":w<CR>", { silent = true })
	vim.keymap.set({ "n", "i", "v" }, "<leader>x", ":x<CR>", { silent = true })

	-- replace current word
	vim.keymap.set("n", "<leader>rw", ":%s/<C-r><C-w>//gc<left><left><left>")
	vim.keymap.set("v", "<leader>rw", ":s/<C-r><C-w>//gc<left><left><left>")

	-- legacy support for the muscle memory
	vim.keymap.set("n", "<leader>rb", ":%s/<C-r><C-w>//gc<left><left><left>")
	vim.keymap.set("v", "<leader>rb", ":s/<C-r><C-w>//gc<left><left><left>")

	-- replace current selection
	vim.keymap.set("n", "<leader>rs", '"hy:%s/<C-r>h//gc<left><left><left>')
	vim.keymap.set("v", "<leader>rs", '""hy:s/<C-r>h//gc<left><left><left>')

	-- replace current word in all quicklist files
	vim.keymap.set("n", "<leader>rq", ":%cfdo s/<C-r><C-w>/")
	vim.keymap.set("v", "<leader>rq", ":cfdo s/<C-r><C-w>/")

	-- quickfix nav
	vim.keymap.set("n", "]q", ":cnext<CR>", { silent = true })
	vim.keymap.set("n", "[q", ":cprev<CR>", { silent = true })

	-- NvimTree mappings
	vim.keymap.set("n", "<leader>ntt", ":NvimTreeToggle<CR>", { silent = true })
	vim.keymap.set("n", "<leader>ntc", ":NvimTreeClose<CR>", { silent = true })
	vim.keymap.set("n", "<leader>ntf", ":NvimTreeFindFile<CR>", { silent = true })

	-- Rename mapping
	vim.keymap.set("n", "<leader>re", ":Rename ")

	-- Terminal mode escape
	vim.keymap.set("t", "<C-o>", "<C-\\><C-n>")

	-- Change working directory mappings
	vim.keymap.set("n", "<leader>cd", ":cd %:p:h<CR>", { silent = true })
	vim.keymap.set("n", "<leader>cg", ":Gcd<CR>", { silent = true })

	-- Disable Ex mode
	vim.keymap.set("n", "Q", "<Nop>")

	-- Helpers
	vim.keymap.set({ "v" }, "<leader>srt", ":!sort<CR>", { silent = true })
	vim.keymap.set({ "v" }, "<leader>uq", ":!uniq<CR>", { silent = true })

	-- Wrapped lines navigation
	vim.keymap.set("n", "j", "gj")
	vim.keymap.set("n", "k", "gk")

	-- Command aliases
	vim.api.nvim_create_user_command("Q", "q", {})
	vim.api.nvim_create_user_command("Qa", "qa", {})
	vim.api.nvim_create_user_command("W", "w", {})
	vim.api.nvim_create_user_command("Wa", "wa", {})
	vim.api.nvim_create_user_command("Wqa", "wqa", {})
	vim.api.nvim_create_user_command("Qwa", "wqa", {})
	vim.api.nvim_create_user_command("E", "e", {})

	-- Command-line abbreviations for common typos with bang
	vim.cmd("cnoreabbrev E! e!")
	vim.cmd("cnoreabbrev W! w!")
	vim.cmd("cnoreabbrev Q! q!")
	vim.cmd("cnoreabbrev Wq wq")
	vim.cmd("cnoreabbrev WQ wq")
	vim.cmd("cnoreabbrev Wq! wq!")
	vim.cmd("cnoreabbrev WQ! wq!")

	-- Realign the whole file
	vim.keymap.set("n", "<leader>D", "ggVG=<CR>", { silent = true })

	vim.keymap.set("n", "<Leader>m", ":make!<CR>", { silent = true })

	-- Highlight captures under cursor
	vim.keymap.set("n", "<space>th", ":TSHighlightCapturesUnderCursor<CR>", { silent = true })

	vim.keymap.set("n", "<leader>tj", ":TestFile --no-keep-going<CR>", { silent = true })

	vim.keymap.set("n", "<leader><t-d>", ":lua DebugNearest()<CR>", { silent = true })

	-- gspace docs sync current buffer (debounced 1s)
	local _gspace_sync_timer = nil
	vim.keymap.set("n", "<leader>gD", function()
		vim.cmd("w")
		local file = vim.fn.expand("%:p")
		if _gspace_sync_timer then
			_gspace_sync_timer:stop()
			_gspace_sync_timer:close()
		end
		_gspace_sync_timer = vim.uv.new_timer()
		_gspace_sync_timer:start(1000, 0, function()
			_gspace_sync_timer:close()
			_gspace_sync_timer = nil
			vim.system({ "gspace", "docs", "sync", file }, {}, function(result)
				vim.schedule(function()
					if result.code == 0 then
						vim.notify("gspace: synced", vim.log.levels.INFO)
					else
						local msg =
							vim.trim((result.stderr ~= "" and result.stderr) or result.stdout or "unknown error")
						vim.notify("gspace: " .. msg, vim.log.levels.ERROR)
					end
				end)
			end)
		end)
	end, { silent = true, desc = "gspace docs sync" })
end

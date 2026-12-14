local M = {}

local function supports_placeholders()
	local uis = vim.api.nvim_list_uis()
	if #uis ~= 1 or not uis[1].stdout_tty or not vim.api.nvim_ui_send then
		return false
	end

	-- Zellij checks its attached host on a graphics query. Its stock parser
	-- rejects U=1, while the renderer with virtual placements accepts it.
	-- Queries allocate no image and use Neovim's normal terminal input path.
	local id = tostring(vim.fn.getpid())
	local prefix = "\27_Gi=" .. id .. ";"
	local accepted
	local listener = vim.api.nvim_create_autocmd("TermResponse", {
		callback = function(event)
			local response = event.data.sequence
			if vim.startswith(response, prefix) then
				accepted = response == prefix .. "OK"
			end
		end,
	})
	vim.api.nvim_ui_send("\27_Gi=" .. id .. ",a=q,U=1,f=24,s=1,v=1;AAAA\27\\")
	vim.wait(300, function()
		return accepted ~= nil
	end)
	vim.api.nvim_del_autocmd(listener)
	return accepted == true
end

function M.setup()
	if not (vim.env.ZELLIJ or (vim.env.TERM or ""):match("^zellij")) or vim.env.TMUX then
		return
	end

	local terminal = require("snacks.image.terminal")
	for _, env in ipairs(terminal.envs()) do
		if env.name == "zellij" then
			-- Snacks calls this hook once on first use, after merging the
			-- environment. Health reads the profile, rendering reads the merge.
			env.setup = function()
				if supports_placeholders() then
					local effective = terminal.env()
					effective.supported, effective.placeholders = true, true
					env.supported, env.placeholders = true, true
				end
			end
			break
		end
	end
end

return M

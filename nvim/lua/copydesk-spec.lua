local function invoke(command, visual)
	return function()
		if vim.fn.exists(":" .. command) ~= 2 then
			vim.notify(
				"Copydesk conversation commands require an updated Studio/Copydesk installation",
				vim.log.levels.WARN
			)
			return
		end
		if visual then
			-- Enter Ex from Visual mode so Neovim supplies the selected line range.
			vim.api.nvim_feedkeys(vim.keycode(":" .. command .. "<CR>"), "n", false)
		else
			vim.cmd(command)
		end
	end
end

-- Continue the document-local <localleader>s namespace without overriding
-- its existing mappings. The conversation shortcuts are global and lazy.
local bindings = {
	{ "t", "CopydeskSession", "Copydesk destination" },
	{ "i", "CopydeskSend", "Copydesk send", true },
	{ "b", "CopydeskQueue", "Copydesk queue", true },
	{ "f", "CopydeskReference", "Copydesk reference", true },
	{ "q", "CopydeskPending", "Copydesk pending" },
	{ "a", "CopydeskSendAll", "Copydesk send all" },
	{ "h", "CopydeskReceipts", "Copydesk receipts" },
	{ "o", "CopydeskLog", "Copydesk activity" },
	{ "u", "CopydeskDisconnect", "Copydesk disconnect" },
	{ "w", "CopydeskDiscard", "Copydesk discard" },
}
local spec = {
	lazy = true,
	opts = {},
	cmd = { "CopydeskConnect", "CopydeskDraft" },
	keys = {},
}
for _, binding in ipairs(bindings) do
	local key, command, desc = "<localleader>s" .. binding[1], binding[2], binding[3]
	table.insert(spec.cmd, command)
	table.insert(spec.keys, { key, invoke(command, false), desc = desc })
	if binding[4] then
		table.insert(spec.keys, { key, invoke(command, true), mode = "x", desc = desc })
	end
end

local data = vim.env.XDG_DATA_HOME
if not data or data == "" then
	data = vim.fn.expand("~/.local/share")
end
local collection = data .. "/dotfiles/copydesk"
if vim.fn.filereadable(collection .. "/lua/copydesk.lua") == 0 then
	collection = vim.fn.expand("~/src/studio/copydesk")
end
if vim.fn.filereadable(collection .. "/lua/copydesk.lua") == 1 then
	spec.dir = collection
	spec.name = "copydesk"
else
	spec[1] = "lanej/copydesk"
end
return spec

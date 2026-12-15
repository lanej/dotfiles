local data = vim.env.XDG_DATA_HOME
if not data or data == "" then
	data = vim.fn.expand("~/.local/share")
end
local collection = data .. "/dotfiles/copydesk"
if vim.fn.filereadable(collection .. "/lua/copydesk.lua") == 0 then
	collection = vim.fn.expand("~/src/studio/copydesk")
end
if vim.fn.filereadable(collection .. "/lua/copydesk.lua") == 1 then
	return {
		dir = collection,
		name = "copydesk",
		lazy = true,
		opts = {},
	}
end

return {
	"lanej/copydesk",
	lazy = true,
	opts = {},
}

local collection = vim.fn.expand("~/src/studio/copydesk")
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

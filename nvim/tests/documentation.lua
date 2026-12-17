-- NVIM_TEST_SITE=<parser site> nvim --headless -u NONE -l nvim/tests/documentation.lua [--write]
local api = vim.api
vim.opt.rtp:prepend(assert(vim.env.NVIM_TEST_SITE))
vim.opt.rtp:prepend("nvim")
vim.opt.rtp:append("nvim/after")
require("rust-return-position")
require("documentation").setup()
vim.cmd.colorscheme("dotfiles")
vim.o.swapfile = false
vim.o.columns = 100
api.nvim__inspect_cell(1, 0, 0)
local colors = require("dotfiles-theme").colors()
local js = {
	"/** Pack with `limit`.",
	" * @param {Parcel} parcel Input.",
	" * @returns {Plan} Best fit.",
	" * @example pack(42)",
	" */",
}
local shell = { "# Pack with `limit`.", "# @param parcel Input.", "# @return Best fit." }
local samples = {
	{
		"Rust",
		"rust",
		{ "/// Pack with `limit`.", "/// # Errors", "/// Returns `PackError` on failure." },
		"fn pack() {}",
	},
	{
		"Go",
		"go",
		{ "// Pack uses [Plan] with `limit`.", "// # Errors", "// Returns an error on failure." },
		"func Pack() {}",
	},
	{
		"Python",
		"python",
		{ '"""Pack with `limit`.', "Args:", "    parcel (Parcel): Input.", ">>> pack(42)", '"""' },
		's = "@param parcel"',
	},
	{ "JavaScript", "javascript", js, "function pack(parcel) {}" },
	{ "TypeScript", "typescript", js, "function pack(parcel: Parcel) {}" },
	{ "TSX", "tsx", js, "function Pack() { return <div /> }" },
	{
		"C",
		"c",
		{ "/** Pack with `limit`.", " * @param parcel Input.", " * @return Best fit.", " */" },
		"int pack(int parcel);",
	},
	{
		"C++",
		"cpp",
		{ "/// Pack with `limit`.", "/// @param parcel Input.", "/// @return Best fit." },
		"int pack(int parcel);",
	},
	{
		"Lua",
		"lua",
		{ "--- Pack with `limit`.", "---@param parcel Parcel", "---@return Plan" },
		"local function pack(parcel) end",
	},
	{
		"Ruby",
		"ruby",
		{ "# Pack with `limit`.", "# @param parcel [Parcel] Input.", "# @return [Plan] Best fit." },
		"def pack(parcel)\nend",
	},
	{ "Bash", "bash", shell, "pack() { :; }" },
	{ "Zsh", "zsh", shell, "pack() { :; }" },
}
local gallery = {}
for _, sample in ipairs(samples) do
	local title, lang, lines, suffix = unpack(sample)
	vim.cmd("enew!")
	local source = vim.list_extend(vim.deepcopy(lines), vim.split(suffix, "\n"))
	api.nvim_buf_set_lines(0, 0, -1, false, source)
	vim.treesitter.start(0, lang)
	vim.treesitter.get_parser():parse(true)
	vim.cmd("redraw!")
	local rows = {}
	for i, line in ipairs(lines) do
		local segments = {}
		for j = 1, #line do
			local char, attr = unpack(api.nvim__inspect_cell(1, i - 1, j - 1))
			assert(char == line:sub(j, j), title .. " cell mismatch on " .. line)
			local color = string.format("#%06X", attr.foreground or 0)
			for word, role in pairs({
				Pack = "prose",
				limit = "reference",
				parcel = "parameter",
				Parcel = "type",
				Errors = "heading",
				["@param"] = "tag",
			}) do
				if line:find(word, 1, true) == j and (word ~= "Pack" or i == 1) then
					assert(color == colors["comment." .. role], title .. " " .. word .. " rendered " .. color)
				end
			end
			local prev = segments[#segments]
			if not prev or prev[2] ~= color or prev[3] ~= (attr.bold or false) then
				table.insert(segments, { "", color, attr.bold or false })
			end
			segments[#segments][1] = segments[#segments][1] .. char
		end
		table.insert(rows, segments)
	end
	table.insert(gallery, { title, rows })
end
-- YARD examples use Ruby syntax, even after blank comment lines.
vim.cmd("enew!")
local ruby = {
	"# @example",
	"#   Pool.new(['localhost'])",
	"#",
	"#   @bp = Pool.new(",
	"#     self)",
	"#   @bp.connections.first.host # => 'localhost'",
	"# @return [Pool] Result",
	"# @example Connect to a pool",
	"#   Pool.new(42)",
	"# @example Pool.new(17)",
	"def pool",
	"  @bp ||= Pool.new(self)",
	"end",
}
api.nvim_buf_set_lines(0, 0, -1, false, ruby)
vim.treesitter.start(0, "ruby")
vim.treesitter.get_parser():parse(true)
vim.cmd("redraw!")
local function ruby_color(row, word, role)
	local col = assert(ruby[row]:find(word, 1, true)) - 1
	local cell = api.nvim__inspect_cell(1, row - 1, col)
	local color = string.format("#%06X", cell[2].foreground or 0)
	assert(color == colors[role], word .. " rendered " .. color .. " instead of " .. role)
end
ruby_color(1, "@example", "comment.tag")
ruby_color(2, "Pool", "syntax.type")
ruby_color(2, "localhost", "syntax.string")
ruby_color(4, "@bp", "syntax.member")
ruby_color(5, "self", "syntax.receiver")
ruby_color(6, "connections", "syntax.function")
ruby_color(7, "@return", "comment.tag")
ruby_color(7, "Result", "comment.prose")
ruby_color(8, "Connect", "comment.prose")
ruby_color(9, "42", "syntax.number")
ruby_color(10, "17", "syntax.number")
ruby_color(12, "self", "syntax.receiver")

-- Documentation syntax inside implementation comments and quoted data stays inert.
for lang, source in pairs({
	rust = "// @param parcel",
	javascript = 'const value = "/** @param parcel */";',
	python = 'value = """@param parcel"""',
	bash = "# @param parcel\necho done",
}) do
	vim.cmd("enew!")
	api.nvim_buf_set_lines(0, 0, -1, false, vim.split(source, "\n"))
	vim.treesitter.start(0, lang)
	vim.treesitter.get_parser():parse(true)
	vim.cmd("redraw!")
	local cell = api.nvim__inspect_cell(1, 0, source:find("@param", 1, true) - 1)
	assert(cell[2].foreground ~= tonumber(colors["comment.tag"]:sub(2), 16), lang .. " highlighted a non-doc tag")
end
local path = "website/src/components/documentation-cells.json"
if arg[1] == "--write" then
	vim.fn.writefile({ vim.json.encode(gallery) }, path)
else
	assert(vim.deep_equal(gallery, vim.json.decode(vim.fn.readfile(path)[1])), "Documentation gallery is stale")
end

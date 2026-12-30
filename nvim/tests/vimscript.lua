-- Run from the repository root or with the isolated query verifier runtime.
local api = vim.api
if not vim.env.NVIM_QUERY_CONFIG then
	vim.opt.rtp:prepend("nvim")
	vim.opt.rtp:append("nvim/after")
end
vim.cmd.colorscheme("dotfiles")
vim.o.columns = 100
local colors = require("dotfiles-theme").colors()
local normal = api.nvim_get_hl(0, { name = "Normal", link = false }).fg
local rows = {
	{
		[[syntax region Foo matchgroup=Bar start=/\$((\@!/ skip=/\\./ end=/)/ keepend]],
		{
			matchgroup = "member",
			Bar = "type",
			start = "member",
			["=/"] = "operator",
			["\\$((\\@!"] = "string",
			["/ "] = "operator",
			skip = "member",
			["\\\\."] = "string",
			[")"] = "string",
			keepend = "keyword",
		},
	},
	{ [[syntax match Word +\<foo.*\>+ contained]], { ["\\<foo.*\\>"] = "string", contained = "keyword" } },
	{ [[g/foo.\+/echo 'hit']], { ["foo.\\+"] = "string", echo = "keyword" } },
	{ [[/begin/,/end/d]], { begin = "string", ["end"] = "string", ["/,/"] = "operator" } },
	{ [[s/foo.\+/bar/g]], { ["/foo.\\+/bar/g"] = "special" } },
	{ "syntax keyword Exit return throw", { ["return"] = "string", throw = "string" } },
	{ "let b:true = 1", { ["b:true"] = "variable" } },
	{ "function! s:Check() abort", { ["s:"] = "operator", Check = "function" } },
	{ "  if &l:filetype ==# 'sh'", { ["&l:"] = "operator", filetype = "variable.reference" } },
	{ "    return v:true", { ["return"] = "exit", ["v:true"] = "boolean.true" } },
	{ "  elseif b:enabled is v:null", { ["b:enabled"] = "variable", ["v:null"] = "null" } },
	{ "    throw 'return'", { throw = "exit", ["'return'"] = "string" } },
	{ "  endif" },
	{ "  return v:false", { ["v:false"] = "boolean.false" } },
	{ "endfunction" },
	{ "call s:Check()", { Check = "function" } },
	{ [[lua require('example').attach()]], { attach = "function" } },
}
local lines = vim.tbl_map(function(row)
	return row[1]
end, rows)
-- Initialize the headless grid before drawing the highlighted buffer.
api.nvim__inspect_cell(1, 0, 0)
api.nvim_buf_set_lines(0, 0, -1, false, lines)
vim.treesitter.start(0, "vim")
vim.treesitter.get_parser(0, "vim"):parse(true)
vim.cmd("redraw!")
for i, row in ipairs(rows) do
	for token, role in pairs(row[2] or {}) do
		local start = assert(row[1]:find(token, 1, true))
		local expected = assert(colors["syntax." .. role])
		for j = 1, #token do
			local char, attr = unpack(api.nvim__inspect_cell(1, i - 1, start + j - 2))
			local actual = ("#%06X"):format(attr.foreground or normal)
			assert(char == token:sub(j, j), "Grid mismatch for " .. token)
			assert(actual == expected, ("%s in %q expected %s, got %s"):format(token, row[1], expected, actual))
		end
	end
end

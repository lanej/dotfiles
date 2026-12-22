-- NVIM_TEST_SITE=<parser site> nvim --headless -u NONE -l nvim/tests/import-highlights.lua
-- These grid checks exercise the parser layer without installing language servers.
-- python-imports.lua also runs the symbol lookup against a live pylsp.
local api = vim.api
vim.opt.rtp:prepend(assert(vim.env.NVIM_TEST_SITE))
vim.opt.rtp:prepend("nvim")
vim.opt.rtp:append("nvim/after")
vim.cmd.colorscheme("dotfiles")
vim.o.swapfile = false
vim.treesitter.language.register("tsx", "typescriptreact")
api.nvim__inspect_cell(1, 0, 0)

local function check(lang, lines)
	local buf = api.nvim_create_buf(false, true)
	api.nvim_set_current_buf(buf)
	api.nvim_buf_set_lines(buf, 0, -1, false, lines)
	vim.bo[buf].filetype = lang
	vim.treesitter.start(buf)
	require("import-highlights")({}, buf)
	vim.cmd("redraw!")
	return function(row, text, group, italic)
		local col = assert(lines[row]:find(text, 1, true))
		local char, attr = unpack(api.nvim__inspect_cell(1, row - 1, col - 1))
		local label = lang .. " " .. lines[row] .. " [" .. text .. "]"
		assert(char == text:sub(1, 1), "Grid mismatch on " .. label)
		if group then
			assert(attr.foreground == api.nvim_get_hl(0, { name = group, link = false }).fg, group .. " on " .. label)
		else
			assert(attr.foreground ~= api.nvim_get_hl(0, { name = "DotfilesImportedFunction" }).fg, label)
		end
		assert((attr.italic or false) == (italic or false), "Alias style on " .. label)
	end
end

local fn, mod = "DotfilesImportedFunction", "DotfilesModule"
local python = check("python", {
	"import json as codec",
	"payload = codec.dumps(item)",
	"dump = lambda codec: codec.dumps(item)",
})
python(1, "json", mod)
python(2, "codec", mod, true)
python(2, "dumps", fn)
python(3, "codec.")
python(3, "dumps")

for _, lang in ipairs({ "typescript", "typescriptreact" }) do
	local expect = check(lang, {
		'import { quote as rate } from "./helpers";',
		'import * as api from "parcel";',
		"function localFn() { return rate(api.validate()); }",
		"function test(rate, api) { return rate(api.validate()); }",
		"localFn();",
	})
	expect(1, "./helpers", mod)
	expect(1, "quote", fn)
	expect(1, "rate", fn, true)
	expect(2, "api", mod, true)
	expect(3, "rate", fn, true)
	expect(3, "api", mod, true)
	expect(3, "validate", fn)
	expect(4, "rate(")
	expect(4, "api.")
	expect(4, "validate")
	expect(5, "localFn", "Function")
end

local rust = check("rust", {
	"use crate::helpers::{quote as rate, validate};",
	"fn render() { rate(validate()); }",
	"fn other(rate: fn()) { rate(); render(); }",
	"mod test {",
	"    use crate::helpers::validate as run;",
	"    fn check() { run(); }",
	"}",
	"fn outside() { run(); }",
})
rust(1, "quote", fn)
rust(1, "rate,", fn, true)
rust(2, "rate", fn, true)
rust(2, "validate", fn)
rust(3, "rate(")
rust(3, "render", "Function")
rust(6, "run", fn, true)
rust(8, "run", "Function")

local go = check("go", {
	"package parcel",
	'import txt "strings"',
	"func render() { txt.TrimSpace(s) }",
	"func test(txt T) { txt.TrimSpace(s) }",
})
go(2, "strings", mod)
go(2, "txt", mod, true)
go(3, "txt", mod, true)
go(4, "txt.")
go(4, "TrimSpace")

-- Run from the checkout with pylsp on PATH and the Python parser on runtimepath.
-- NVIM_TEST_SITE=<parser site> nvim --headless -u NONE -i NONE -l nvim/tests/python-imports.lua
local api = vim.api
if vim.env.NVIM_TEST_SITE then
	vim.opt.rtp:prepend(vim.env.NVIM_TEST_SITE)
end
vim.opt.rtp:prepend("nvim")
vim.opt.rtp:append("nvim/after")
vim.cmd.colorscheme("dotfiles")
require("lsp")
vim.o.swapfile = false
vim.diagnostic.enable(false)
api.nvim__inspect_cell(1, 0, 0)

local root = vim.fn.tempname()
vim.fn.mkdir(root, "p")
vim.fn.writefile({}, root .. "/__init__.py")
vim.fn.writefile({
	"class Parcel: pass",
	"LIMIT = 5",
	"limit = 2",
	"def _read(): pass",
	"def present(): pass",
}, root .. "/helpers.py")
vim.fn.writefile({
	"from functools import lru_cache",
	"from .helpers import (",
	"    Parcel, LIMIT, limit,",
	"    _read as read, present,",
	")",
	"from os import path",
	"from unknown_package import unknown_name",
	"",
	"def render():",
	"    return present(read())",
	"",
	"def other():",
	"    from helpers import limit as read",
	"    return read",
	"import json as codec",
	"def preview(item):",
	"    return codec.dumps(render(item))",
	"def shadow(read, codec):",
	"    return codec.dumps(read())",
	"def folder():",
	"    return path.dirname('demo')",
}, root .. "/example.py")

local function test()
	vim.cmd.edit(vim.fn.fnameescape(root .. "/example.py"))
	local buf = api.nvim_get_current_buf()
	vim.bo.filetype = "python"
	vim.treesitter.start(buf)
	local config = require("lspconfig-spec").opts.servers.pylsp
	local id = assert(vim.lsp.start(vim.tbl_extend("force", config, {
		name = "pylsp",
		cmd = { "pylsp" },
		root_dir = root,
	})))
	local function cell(row, text)
		local line = api.nvim_buf_get_lines(buf, row - 1, row, false)[1]
		local col = assert(line:find(text, 1, true))
		local char, attr = unpack(api.nvim__inspect_cell(1, row - 1, col - 1))
		assert(char == text:sub(1, 1), "Grid mismatch for " .. text)
		return attr
	end
	local function color(row, text)
		return cell(row, text).foreground
	end
	local function wait_for_function(row, text)
		assert(
			vim.wait(10000, function()
				vim.cmd("redraw!")
				return color(row, text) == api.nvim_get_hl(0, { name = "DotfilesImportedFunction", link = false }).fg
			end, 50),
			"Missing function color on " .. text
		)
	end

	wait_for_function(1, "lru_cache")
	local fn = color(1, "lru_cache")
	local ordinary = api.nvim_get_hl(0, { name = "Function", link = false }).fg
	local module = api.nvim_get_hl(0, { name = "DotfilesModule", link = false }).fg
	assert(fn ~= ordinary and fn ~= module and module ~= ordinary)
	assert(color(10, "present") == fn and color(9, "render") == ordinary and color(17, "render") == ordinary)
	assert(color(2, "helpers") == module and color(15, "json") == module and color(17, "codec") == module)
	assert(color(17, "dumps") == fn and color(21, "dirname") == fn and color(6, "path") == module)
	assert(not cell(4, "_read").italic and cell(4, "read,").italic and cell(10, "read").italic)
	assert(cell(15, "codec").italic and cell(17, "codec").italic)
	assert(color(19, "read") ~= fn and color(19, "dumps") ~= fn and not cell(19, "codec").italic)
	assert(color(19, "codec") ~= module and not cell(19, "read").italic)
	assert(color(13, "read") ~= fn, "Same alias in another scope was recolored")
	assert(color(4, "present") == fn and color(4, "_read") == fn and color(4, "read,") == fn)
	assert(color(4, "as") ~= fn)
	assert(color(3, "Parcel") ~= fn and color(3, "LIMIT") ~= fn and color(3, "limit") ~= fn)
	assert(color(7, "unknown_name") ~= fn and color(7, "unknown_name") ~= module)

	api.nvim_buf_set_lines(buf, 3, 4, false, { "    limit as read, present as display," })
	api.nvim_exec_autocmds("CursorHold", { buffer = buf })
	wait_for_function(4, "display")
	assert(color(4, "read") ~= fn, "Previous alias retained its function color")
	vim.lsp.buf_detach_client(buf, id)
	vim.cmd("redraw!")
	assert(color(4, "display") ~= fn, "Highlight survived LSP detach")
end

local ok, err = xpcall(test, debug.traceback)
vim.fn.delete(root, "rf")
assert(ok, err)

-- Exercise the adapter against the locked Snacks placement state in real Neovim
-- windows. The Python driver attaches an actual 240x65 RPC UI before executing this chunk.
local snacks_path = assert(..., "missing locked Snacks checkout")
vim.opt.runtimepath:prepend(snacks_path)
vim.opt.runtimepath:prepend(vim.fn.getcwd() .. "/nvim")
local snacks = require("snacks")
local placement = snacks.image.placement
local terminal = snacks.image.terminal

vim.wo.number = true
vim.wo.signcolumn = "yes"
local buf = vim.api.nvim_get_current_buf()
vim.api.nvim_buf_set_lines(buf, 0, -1, false, { "  ```mermaid", "  graph LR; A --> B", "  ```" })

terminal.env = function()
	return { placeholders = true }
end
terminal.size = function()
	return { cell_width = 10, cell_height = 20, scale = 1 }
end

-- Only creation/conversion are substituted. The real upstream state() still
-- runs, including its native-resolution limit and window selection.
placement.new = function(b, src, opts)
	return setmetatable({
		buf = b,
		opts = opts,
		img = { src = src, info = { size = { width = 600, height = 100 }, dpi = { width = 96, height = 96 } } },
	}, { __index = placement })
end

local function check(actual, expected, reason)
	assert(actual == expected, ("%s: expected %s, got %s"):format(reason, tostring(expected), tostring(actual)))
end

local function opts(kind, inline)
	return { type = kind, inline = inline, pos = { 1, 2 }, range = { 1, 2, 3, 5 }, max_width = 80, max_height = 40 }
end

local sizing = require("mermaid-sizing")
sizing.setup()
local wrapped = placement.new
sizing.setup()
check(placement.new, wrapped, "setup is idempotent")

vim.cmd.redraw({ bang = true })
check(vim.api.nvim_win_get_width(0), 240, "RPC UI establishes the requested editor width")
local chart = placement.new(buf, "123-content.chart.mmd", opts("chart", true))
check(chart.opts.auto_resize, true, "Mermaid updates on window resize")
local wide = chart:state().loc
check(wide.width, 180, "wide Mermaid reaches the configured cap even above native size")
check(wide.height, 15, "physical cell aspect ratio is preserved")

local original = vim.api.nvim_get_current_win()
vim.cmd("vsplit")
local split = vim.api.nvim_get_current_win()
vim.wo.number = true
vim.wo.signcolumn = "yes"
vim.api.nvim_win_set_width(split, 70)
vim.cmd.redraw({ bang = true })
local info = vim.fn.getwininfo(split)[1]
local available = info.width - info.textoff - 2
local narrow = chart:state().loc
check(narrow.width, available, "narrow split subtracts gutter and fence indent")
check(narrow.height, math.floor(available / 12 + 0.5), "narrow split preserves aspect ratio")

vim.api.nvim_win_set_width(split, 90)
vim.cmd.redraw({ bang = true })
info = vim.fn.getwininfo(split)[1]
check(chart:state().loc.width, info.width - info.textoff - 2, "resizing an existing placement grows it")
vim.api.nvim_win_close(split, true)
vim.api.nvim_set_current_win(original)
vim.cmd.redraw({ bang = true })
check(chart:state().loc.width, 180, "closing the narrow split restores full width")

chart.img.info.size = { width = 100, height = 1000 }
local tall = chart:state().loc
check(tall.height, 40, "tall Mermaid is bounded by the height cap")
check(tall.width, 8, "height cap preserves physical aspect ratio")

chart.img.info.size = { width = 600, height = 100 }
-- Use a real horizontal split to constrain the available height.
vim.cmd("split")
local short = vim.api.nvim_get_current_win()
vim.api.nvim_win_set_height(short, 8)
vim.cmd.redraw({ bang = true })
local short_height = vim.api.nvim_win_get_height(short)
check(chart:state().loc.height, short_height, "short window limits diagram height")
check(chart:state().loc.width, short_height * 12, "short window constrains width proportionally")
vim.api.nvim_win_close(short, true)
vim.cmd.redraw({ bang = true })

for _, case in ipairs({
	{ "photo.png", "image", true },
	{ "formula.math.tex", "math", true },
	{ "other.chart.svg", "chart", true },
	{ "123-content.chart.mmd", "chart", false },
}) do
	local p = placement.new(buf, case[1], opts(case[2], case[3]))
	check(p.state, placement.state, "non-inline-Mermaid placement keeps upstream state: " .. case[1])
	check(p.opts.auto_resize, nil, "other placement resize policy unchanged: " .. case[1])
	check(p:state().loc.width, 60, "other placement does not upscale: " .. case[1])
end

local tiny = placement.new(buf, "tiny.png", opts("image", true))
tiny.img.info.size = { width = 4, height = 4 }
check(tiny:state().loc.width, 1, "tiny ordinary image remains native-sized to the nearest cell")

local image = require("mermaid").image_options()
local args = image.convert.mermaid
check(args[#args - 1], "-s", "Mermaid renderer requests supersampling")
check(args[#args], "3", "Mermaid renderer uses the fixed 3x scale")
local theme = require("dotfiles-theme").mermaid_config()
local contents = table.concat(vim.fn.readfile(theme, "b"), "\n")
check(image.cache:sub(-64), vim.fn.sha256(contents .. "\nmermaid-scale=3"), "cache includes rendering scale")
print("Mermaid sizing: responsive width, gutters, aspect ratio, height, cache and image isolation passed")

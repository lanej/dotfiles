local M = {}

local MAX_WIDTH = 180 -- columns
local MAX_HEIGHT = 40 -- rows

-- Fit using physical cell dimensions, not a square-cell approximation.
local function fit(pixels, cell, width, height)
	if pixels.width <= 0 or pixels.height <= 0 or cell.cell_width <= 0 or cell.cell_height <= 0 then
		return
	end
	local aspect = pixels.width / pixels.height * cell.cell_height / cell.cell_width
	local columns = math.min(width, height * aspect)
	return math.max(1, math.floor(columns + 0.5)), math.max(1, math.floor(columns / aspect + 0.5))
end

local installed = false

function M.setup()
	if installed then
		return
	end

	-- The pinned Snacks inline adapter forwards type="chart" and the generated
	-- .chart.mmd source, but has no per-language sizing hook. Wrap just these
	-- placements; keep upstream sizing and lifecycle for all other images.
	local placement = require("snacks.image.placement")
	local terminal = require("snacks.image.terminal")
	local util = require("snacks.image.util")
	local new = placement.new
	placement.new = function(buf, src, opts)
		if not (opts and opts.inline and opts.type == "chart" and src:match("%.chart%.mmd$")) then
			return new(buf, src, opts)
		end

		local p = new(buf, src, vim.tbl_extend("force", opts, { auto_resize = true }))
		local state = p.state
		p.state = function(self)
			local result = state(self)
			if #result.wins == 0 then
				return result
			end

			-- Extmarks are buffer-local, so a buffer displayed in multiple splits
			-- must fit the smallest visible text area. Snacks pads by range[2].
			local width, height = MAX_WIDTH, MAX_HEIGHT
			local offset = self.opts.range and self.opts.range[2] or self.opts.pos[2]
			for _, win in ipairs(result.wins) do
				local info = vim.fn.getwininfo(win)[1]
				if info then
					width = math.min(width, info.width - info.textoff - offset)
					height = math.min(height, info.height)
				end
			end

			local pixels = self.img.info and self.img.info.size or util.dim(self.img.file)
			local cols, rows = fit(pixels, terminal.size(), math.max(1, width), math.max(1, height))
			if cols then
				result.loc.width, result.loc.height = cols, rows
			end
			return result
		end
		return p
	end
	installed = true
end

return M

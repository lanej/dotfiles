-- Use Markview's portable prose decorations and task-state symbols.
-- Markview's preview, link actions and task states stay native.
local config = vim.tbl_deep_extend("force", require("markview.presets").no_nerd_fonts, {
	preview = {
		filetypes = { "markdown" },
		ignore_buftypes = {},
	},
	markdown = {
		code_blocks = {
			label_hl = "MarkviewCodeInfo",
			sign = false,
		},
		headings = {
			shift_width = 0,
		},
		list_items = {
			shift_width = 1,
			indent_size = 1,
		},
	},
	markdown_inline = {
		checkboxes = {
			checked = { scope_hl = false },
			unchecked = { scope_hl = false },
		},
	},
})

-- Plain heading text preserves hierarchy without application-specific fills.
for level = 1, 6 do
	config.markdown.headings["heading_" .. level] = { style = "simple" }
end
config.markdown.headings.setext_1 = { style = "simple", sign = "" }
config.markdown.headings.setext_2 = { style = "simple", sign = "" }

return config

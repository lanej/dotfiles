-- luacheck: globals vim
-- Pure byte-range regression cases. The live screenshot test separately proves
-- Tree-sitter macro scoping, highlight priority, and final screen-cell colors.
local source = debug.getinfo(1, "S").source:sub(2)
local module = vim.fn.fnamemodify(source, ":h:h") .. "/nvim/lua/rust-format-interpolation.lua"
local refine = dofile(module)

local function verify(text, expected)
	local tokens = refine.tokenize(text)
	assert(#tokens == #expected, text .. ": expected " .. #expected .. " tokens, got " .. #tokens)
	for index, value in ipairs(expected) do
		local actual = tokens[index]
		assert(actual.kind == value[1], text .. ": token " .. index .. " kind: " .. actual.kind)
		assert(actual.text == value[2], text .. ": token " .. index .. " text: " .. actual.text)
		assert(text:sub(actual.start_byte + 1, actual.end_byte) == actual.text, "range not byte-exact")
		assert(actual.start_byte < actual.end_byte, "empty interpolation range")
	end
end

verify("value={total}", {
	{ "interpolation", "{" },
	{ "reference", "total" },
	{ "interpolation", "}" },
})
verify("shown={total:>4}", {
	{ "interpolation", "{" },
	{ "reference", "total" },
	{ "interpolation", ":>4" },
	{ "interpolation", "}" },
})
verify("{{total}}", {})
verify("{{{total}}}", {
	{ "interpolation", "{" },
	{ "reference", "total" },
	{ "interpolation", "}" },
})
verify("plain text", {})
verify("literal {unclosed", {})
verify("invalid {x-y}", {})
verify("{} {:?} {2}", {
	{ "interpolation", "{" }, { "interpolation", "}" },
	{ "interpolation", "{" }, { "interpolation", ":?" }, { "interpolation", "}" },
	{ "interpolation", "{" }, { "position", "2" }, { "interpolation", "}" },
})

-- Parser failures must surface in the buffer contract; uncolored placeholders
-- are not considered intentional when the provider itself failed.
local saved_parser = vim.treesitter.get_parser
vim.treesitter.get_parser = function()
	error("synthetic Rust parser failure")
end
local bad_buffer = vim.api.nvim_create_buf(false, true)
vim.bo[bad_buffer].filetype = "rust"
refine.attach(bad_buffer)
local failure = vim.b[bad_buffer].dotfiles_rust_format_interpolation_error
assert(type(failure) == "string" and failure:find("synthetic Rust parser failure", 1, true), "parser failure was hidden")
vim.treesitter.get_parser = saved_parser
vim.api.nvim_buf_delete(bad_buffer, { force = true })

vim.cmd("qa!")

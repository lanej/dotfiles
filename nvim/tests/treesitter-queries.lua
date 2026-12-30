-- Run in an isolated runtime with the locked installer and repository queries.
local config = assert(vim.env.NVIM_QUERY_CONFIG)
local plugin = assert(vim.env.NVIM_QUERY_PLUGIN)
local site = vim.fn.stdpath("data") .. "/site"
vim.opt.rtp = { config, site, vim.env.VIMRUNTIME, plugin, config .. "/after" }
require("nvim-treesitter").setup()
require("treesitter-install").register(config)

-- ecma is a shared query language, not an installable parser.
local consumers = { ecma = { "javascript", "typescript", "tsx" } }
local managed = {}
local checks = {}
for _, directory in ipairs({ "queries", "after/queries", "grammars/bnf/queries" }) do
	for _, path in ipairs(vim.fn.glob(config .. "/" .. directory .. "/**/*.scm", false, true)) do
		local language, kind = path:match("/([^/]+)/([^/]+)%.scm$")
		if directory == "grammars/bnf/queries" then
			language = "bnf"
		end
		local real = assert(vim.uv.fs_realpath(path))
		managed[real] = {}
		for _, target in ipairs(consumers[language] or { language }) do
			checks[target] = checks[target] or {}
			checks[target][kind] = true
			managed[real][target] = false
		end
	end
end
assert(next(managed), "No managed queries found")
local languages = vim.tbl_keys(checks)
table.sort(languages)
local finished, success = require("nvim-treesitter").install(languages, { max_jobs = 4 }):pwait(300000)
assert(finished and success, "Failed to provision locked query parsers")
-- Newly created runtime directories must be visible to the runtime lookup.
vim.o.runtimepath = vim.o.runtimepath

local failures = {}
local count = 0
for _, language in ipairs(languages) do
	local parser = site .. "/parser/" .. language .. ".so"
	local loaded, err = vim.treesitter.language.add(language, { path = parser })
	assert(loaded and vim.uv.fs_stat(parser), language .. ": missing installed parser: " .. tostring(err))
	for _, kind in ipairs(vim.tbl_keys(checks[language])) do
		local files = vim.treesitter.query.get_files(language, kind)
		local context = language .. "/" .. kind .. " (" .. table.concat(files, ", ") .. ")"
		local ok, query = pcall(vim.treesitter.query.get, language, kind)
		if not ok or not query then
			failures[#failures + 1] = context .. ": " .. tostring(query)
		else
			count = count + 1
		end
		for _, file in ipairs(files) do
			local real = vim.uv.fs_realpath(file)
			if real and managed[real] and managed[real][language] ~= nil then
				managed[real][language] = true
			end
		end
	end
end
for path, targets in pairs(managed) do
	for language, seen in pairs(targets) do
		if not seen then
			failures[#failures + 1] = language .. ": managed query not included in an effective query: " .. path
		end
	end
end
assert(#failures == 0, table.concat(failures, "\n"))
print(("PASS: compiled %d effective queries against %d installed parsers"):format(count, #languages))

-- Use the same native grid regression with the explicitly loaded Vim parser.
dofile(config .. "/tests/vimscript.lua")

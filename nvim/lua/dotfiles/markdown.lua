return function()
	-- Legacy Markdown syntax uses the same language grammars inside fences.
	vim.g.markdown_fenced_languages = require("markdown-fenced-languages")

	vim.api.nvim_create_augroup("filetype_markdown", { clear = true })
	vim.api.nvim_create_autocmd("BufWritePre", {
		group = "filetype_markdown",
		pattern = { "*.md", "*.qmd" },
		callback = function(ev)
			-- Only align files with unstaged edits on disk. A write must not
			-- introduce formatting changes to a clean or fully staged file.
			local path = vim.api.nvim_buf_get_name(ev.buf)
			if vim.fn.executable("git") == 0 or vim.fn.filereadable(path) == 0 then
				return
			end
			local diff = vim.system({
				"git",
				"-C",
				vim.fs.dirname(path),
				"--literal-pathspecs",
				"diff",
				"--quiet",
				"--",
				vim.fs.basename(path),
			}):wait(500)
			if diff.code ~= 1 then
				return
			end

			local ok, parser = pcall(vim.treesitter.get_parser, ev.buf, "markdown")
			if not ok or not parser then
				return
			end
			local tree = parser:parse()[1]
			if not tree then
				return
			end
			local qok, query = pcall(vim.treesitter.query.parse, "markdown", "(pipe_table) @table")
			if not qok or not query then
				return
			end
			local ranges = {}
			for _, node in query:iter_captures(tree:root(), ev.buf) do
				local sr, _, er, ec = node:range()
				-- tree-sitter end positions are exclusive; if end_col==0 the last line isn't included
				if ec == 0 and er > sr then
					er = er - 1
				end
				table.insert(ranges, { sr, er })
			end
			if #ranges == 0 then
				return
			end
			for i = #ranges, 1, -1 do
				local sr, er = ranges[i][1], ranges[i][2]
				local lines = vim.api.nvim_buf_get_lines(ev.buf, sr, er + 1, false)
				local aligned = require("markdown-tables").align(lines)
				if aligned and not vim.deep_equal(lines, aligned) then
					vim.api.nvim_buf_set_lines(ev.buf, sr, er + 1, false, aligned)
				end
			end
		end,
	})
end

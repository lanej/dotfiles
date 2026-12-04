local M = {}

local function source(uri)
	local path = vim.uri_to_fname(uri)
	local buf = vim.fn.bufnr(path)
	local lines, filetype
	if buf >= 0 and vim.api.nvim_buf_is_loaded(buf) then
		lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
		filetype = vim.bo[buf].filetype
	else
		lines = vim.fn.readfile(path)
	end
	if #lines == 0 then
		lines = { "" }
	end
	if not filetype or filetype == "" then
		filetype = vim.filetype.match({ filename = path, contents = lines })
	end
	return { path = path, filetype = filetype, before = lines }
end

-- Model only text edits. Resource operations need an explicit whole-action fallback.
function M.pages(edit, offset_encoding)
	local buffers = {}
	local ok, result = pcall(function()
		if edit.documentChanges then
			for _, change in ipairs(edit.documentChanges) do
				if change.kind then
					error("Source preview does not support resource operation: " .. tostring(change.kind), 0)
				end
			end
		end

		local pages, documents = {}, {}
		local function apply(uri, edits)
			local document = documents[uri]
			if not document then
				local page = source(uri)
				local buf = vim.api.nvim_create_buf(false, true)
				buffers[#buffers + 1] = buf
				vim.api.nvim_buf_set_lines(buf, 0, -1, false, page.before)
				document = { page = page, buf = buf }
				documents[uri] = document
				pages[#pages + 1] = page
			end
			vim.lsp.util.apply_text_edits(vim.deepcopy(edits), document.buf, offset_encoding)
		end

		if edit.documentChanges then
			for _, change in ipairs(edit.documentChanges) do
				apply(change.textDocument.uri, change.edits)
			end
		else
			local changes = edit.changes or {}
			local uris = vim.tbl_keys(changes)
			table.sort(uris)
			for _, uri in ipairs(uris) do
				apply(uri, changes[uri])
			end
		end

		local diff = vim.text and vim.text.diff or vim.diff
		for _, document in pairs(documents) do
			local page = document.page
			page.after = vim.api.nvim_buf_get_lines(document.buf, 0, -1, false)
			page.hunks = diff(
				table.concat(page.before, "\n") .. "\n",
				table.concat(page.after, "\n") .. "\n",
				{ result_type = "indices" }
			)
		end
		return pages
	end)
	for _, buf in ipairs(buffers) do
		if vim.api.nvim_buf_is_valid(buf) then
			pcall(vim.api.nvim_buf_delete, buf, { force = true })
		end
	end
	if not ok then
		return nil, tostring(result)
	end
	return result
end

return M

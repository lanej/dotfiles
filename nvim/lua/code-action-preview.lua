local M = {}
local native = require("fzf-lua.previewer.builtin").buffer_or_file
local codeaction = require("fzf-lua.previewer.codeaction").builtin
local preview = native:extend()
local ns = vim.api.nvim_create_namespace("dotfiles-code-action-preview")

local function message(lines, title, filetype)
	return {
		content = lines,
		filetype = filetype or "text",
		title = " " .. (title or "Code action") .. " ",
		line = 1,
		do_not_cache = true,
	}
end

function preview:new(o, opts)
	native.new(self, o, opts)
	self._resolved_actions, self.messages = {}, {}
	self.diff_opts = { ctxlen = 3 }
	self.page, self.before = 1, false
	return self
end

function preview:parse_entry(entry_str)
	local idx = tonumber(entry_str:match("^%s*(%d+)%."))
	local choice = idx and self.opts._items[idx]
	if not choice then
		return message({ "No code action selected." })
	end
	if self.selected ~= idx then
		self.selected, self.page, self.before, self.page_count = idx, 1, false, 0
	end
	self.selected_entry = entry_str
	local tuple = choice.ctx and { choice.ctx.client_id, choice.action } or choice
	local resolved = self._resolved_actions[idx]
	if resolved then
		if resolved.err then
			return message({ "Could not resolve this code action: " .. resolved.err.message })
		elseif not resolved.tuple then
			return message({ "The language server returned no resolved code action." })
		end
		tuple = resolved.tuple
	end
	local action = tuple[2]
	if not action.edit then
		if not self.messages[idx] then
			-- Reuse FzfLua's resolver, including its server-specific action handling.
			self.messages[idx] = { "Resolving code action…" }
			local ok, lines = pcall(codeaction.preview_action_tuple, self, idx, function()
				self.messages[idx] = nil
				vim.schedule(function()
					if
						self.selected == idx
						and self.last_entry == self.selected_entry
						and self.win
						and self.win._previewer == self
						and self.win:validate_preview()
					then
						self:display_entry(self.selected_entry)
					end
				end)
			end)
			self.messages[idx] = ok and lines or { "Could not preview this code action: " .. tostring(lines) }
		end
		return message(self.messages[idx])
	end
	local client = vim.lsp.get_client_by_id(tuple[1])
	if not client then
		return message({ "The language server has stopped." })
	end
	local pages, err = require("code-action-edits").pages(action.edit, client.offset_encoding)
	if not pages then
		-- File operations need a virtual filesystem to model faithfully. Show the
		-- complete edit instead of silently dropping operations or editing files.
		return message(
			vim.list_extend({ "-- " .. err, "" }, vim.split(vim.inspect(action.edit), "\n", { plain = true })),
			"Workspace edit · source preview unavailable",
			"lua"
		)
	end
	self.page_count = #pages
	if #pages == 0 then
		return message({ "This code action has no text changes to preview." })
	end
	self.page = math.min(self.page, #pages)
	local page = pages[self.page]
	local side, other = self.before and "Before" or "After", self.before and "After" or "Before"
	local added, deleted = 0, 0
	for _, hunk in ipairs(page.hunks) do
		deleted, added = deleted + hunk[2], added + hunk[4]
	end
	local content = self.before and page.before or page.after
	local hunk = page.hunks[1]
	local line = hunk and hunk[self.before and 1 or 3] or 1
	local title = " " .. side
	if #pages > 1 then
		title = title .. string.format(" %d/%d · Alt-n/p", self.page, #pages)
	end
	title = title
		.. string.format(
			" · %s · +%d −%d · Tab: %s",
			vim.fn.pathshorten(vim.fn.fnamemodify(page.path, ":~:.")),
			added,
			deleted,
			other
		)
	return {
		path = page.path,
		content = content,
		filetype = page.filetype,
		line = math.min(math.max(line, 1), math.max(#content, 1)),
		title = title .. " ",
		do_not_cache = true,
		hunks = page.hunks,
		before = self.before,
	}
end

function preview:preview_buf_post(entry)
	native.preview_buf_post(self, entry)
	local buf = self.preview_bufnr
	vim.bo[buf].modifiable = false
	vim.api.nvim_buf_clear_namespace(buf, ns, 0, -1)
	local signs = require("dotfiles-theme").signs("hunk")
	local line_count = vim.api.nvim_buf_line_count(buf)
	for _, hunk in ipairs(entry.hunks or {}) do
		local start, count = hunk[entry.before and 1 or 3], hunk[entry.before and 2 or 4]
		local other = hunk[entry.before and 4 or 2]
		local kind = other > 0 and "Change" or entry.before and "Delete" or "Add"
		if count > 0 then
			for row = start - 1, start + count - 2 do
				vim.api.nvim_buf_set_extmark(buf, ns, row, 0, {
					line_hl_group = "GitSigns" .. kind .. "LnInline",
					sign_text = signs[kind:lower()].text,
					sign_hl_group = "GitSigns" .. kind,
					priority = 150,
				})
			end
		else
			kind = entry.before and "Add" or "Delete"
			local detail = string.format(
				" %d lines %s · Tab: %s",
				other,
				entry.before and "added" or "deleted",
				entry.before and "After" or "Before"
			)
			vim.api.nvim_buf_set_extmark(buf, ns, math.min(math.max(start - 1, 0), line_count - 1), 0, {
				sign_text = signs[kind:lower()].text,
				sign_hl_group = "GitSigns" .. kind,
				virt_text = { { detail, "GitSigns" .. kind } },
				virt_text_pos = "eol",
			})
		end
	end
end

function preview:change_page(delta, entry_str)
	-- A pending selection must keep its scheduled preview when paging is pressed.
	if not entry_str or entry_str ~= self.selected_entry or entry_str ~= self.last_entry then
		return
	end
	if delta == 0 then
		self.before = not self.before
	elseif (self.page_count or 0) > 1 then
		self.page = (self.page - 1 + delta) % self.page_count + 1
	end
	self:display_entry(self.selected_entry)
end

local function page_action(delta, description)
	return {
		fn = function(items)
			local win = require("fzf-lua").utils.fzf_winobj()
			if win and win._previewer and win._previewer.change_page then
				win._previewer:change_page(delta, items[1])
			end
		end,
		exec_silent = true,
		desc = description,
	}
end

function M.options()
	return {
		actions = {
			tab = page_action(0, "preview before/after"),
			["alt-n"] = page_action(1, "next preview file"),
			["alt-p"] = page_action(-1, "previous preview file"),
		},
		previewer = vim.tbl_extend("force", {}, require("fzf-lua.config").globals.previewers.builtin, {
			snacks_image = { enabled = false },
			render_markdown = { enabled = false },
			_ctor = function()
				return preview
			end,
		}),
		winopts = {
			relative = "editor",
			width = 0.8,
			height = 0.7,
			preview = {
				layout = "vertical",
				vertical = "down:65%",
				winopts = { number = true, relativenumber = false, signcolumn = "yes:1", cursorline = false },
			},
		},
	}
end

return M

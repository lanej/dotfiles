local M = {}

function M.image_options(cache)
	local config = require("dotfiles-theme").mermaid_config()
	local contents = table.concat(vim.fn.readfile(config, "b"), "\n")
	return {
		enabled = true,
		-- Snacks keys conversions by source, not renderer configuration. A new
		-- palette needs a fresh namespace while retained source caches stay intact.
		cache = (cache or vim.fn.stdpath("cache") .. "/snacks/image") .. "/sage-" .. vim.fn.sha256(contents),
		convert = {
			mermaid = { "-i", "{src}", "-o", "{file}", "-b", "transparent", "-c", config, "-s", "{scale}" },
		},
	}
end

local function report(message, level)
	vim.notify(message, level or vim.log.levels.ERROR, { title = "Mermaid preview" })
end

local function guarded(callback)
	return function(...)
		local ok, err = pcall(callback, ...)
		if not ok then
			report(tostring(err))
		end
	end
end

local function open_pane(file)
	vim.system(
		{ "zellij-pane", "image", "--name", "Mermaid preview", file },
		{ text = true, timeout = 10000 },
		vim.schedule_wrap(function(result)
			if result.code ~= 0 then
				local detail = vim.trim(result.stderr or "")
				report("Cannot open the image pane: " .. (detail ~= "" and detail or "zellij-pane failed or timed out"))
			end
		end)
	)
end

function M.preview()
	local buf, win = vim.api.nvim_get_current_buf(), vim.api.nvim_get_current_win()
	local cursor = vim.api.nvim_win_get_cursor(win)
	local tick = vim.api.nvim_buf_get_changedtick(buf)
	local image = require("snacks.image")
	local zellij = vim.env.ZELLIJ ~= nil or (vim.env.TERM or ""):match("^zellij") ~= nil

	local parsed, parser = pcall(vim.treesitter.get_parser, buf)
	if not parsed or not parser then
		return report("The Markdown parser is unavailable. Run :TSInstall markdown, then reopen the document.")
	end

	image.doc.find(
		buf,
		guarded(function(matches)
			local selected
			for _, match in ipairs(matches) do
				if
					match.lang == "mermaid"
					and match.range
					and cursor[1] >= match.range[1]
					and cursor[1] <= match.range[3]
				then
					selected = match
					break
				end
			end
			if not selected then
				return report("Place the cursor inside a fenced mermaid code block, then run :MermaidPreview.")
			end
			if vim.fn.executable("mmdc") ~= 1 then
				return report("Mermaid CLI is unavailable. Enable tools.mermaid and run make install to install mmdc.")
			end
			if vim.fn.executable("magick") ~= 1 and vim.fn.executable("identify") ~= 1 then
				return report("ImageMagick is unavailable. Enable tools.imagemagick and run make install.")
			end
			if zellij and vim.fn.executable("zellij-pane") ~= 1 then
				return report(
					"The Zellij image helper is unavailable. Run make zellij-helpers, then retry :MermaidPreview."
				)
			end

			local render = guarded(function()
				if not zellij and not image.terminal.env().supported then
					return report(
						"This terminal cannot display Snacks images. Use Kitty or Ghostty, or the Zellij image preview."
					)
				end
				-- Reuse Snacks' source cache, renderer configuration, and async conversion.
				-- Zellij's ordinary image placements work without enabling inline placeholders.
				image.convert
					.convert({
						src = selected.src,
						on_done = vim.schedule_wrap(guarded(function(convert)
							if convert:error() then
								return report("Cannot render the Mermaid diagram:\n" .. convert:error())
							end
							if zellij then
								return open_pane(convert.file)
							end
							if
								vim.api.nvim_get_current_win() ~= win
								or vim.api.nvim_get_current_buf() ~= buf
								or vim.api.nvim_buf_get_changedtick(buf) ~= tick
								or not vim.deep_equal(vim.api.nvim_win_get_cursor(win), cursor)
							then
								return report(
									"The diagram is ready. Run :MermaidPreview again at its code fence to show it.",
									vim.log.levels.INFO
								)
							end
							image.hover()
						end)),
					})
					:run()
			end)
			if zellij then
				render()
			else
				image.terminal.detect(render)
			end
		end),
		{ from = cursor[1], to = cursor[1] + 1 }
	)
end

function M.setup()
	vim.api.nvim_create_user_command("MermaidPreview", guarded(M.preview), {
		desc = "Preview the Mermaid code fence under the cursor",
	})
end

return M

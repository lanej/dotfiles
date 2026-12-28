local Direction = require("zellij.protobuf").enum("Direction")
local directions = {
	h = Direction.DIRECTION_LEFT,
	j = Direction.DIRECTION_DOWN,
	k = Direction.DIRECTION_UP,
	l = Direction.DIRECTION_RIGHT,
}
local M = {}

local function navigate(pane, direction)
	local function query(name, json)
		local output = coroutine.yield({ [name] = json and { output_json = true } or {} }, true)
		return json and vim.json.decode(output) or output
	end
	local function owner()
		local rows = vim.split(query("list_clients"), "\n", { trimempty = true })
		assert(
			rows[1] and rows[1]:match("^CLIENT_ID%s+ZELLIJ_PANE_ID%s+RUNNING_COMMAND%s*$"),
			"Invalid Zellij client listing"
		)
		assert(#rows <= 2, "Pane navigation needs one attached client; use Ctrl-f h/j/k/l")
		local attached = {}
		for _, tab in ipairs(query("list_tabs", true)) do
			for _, id in ipairs(tab.other_focused_clients) do
				attached[id] = tab
			end
		end
		local count, client, tab = 0, nil, nil
		for id, focused_tab in pairs(attached) do
			count, client, tab = count + 1, id, focused_tab
		end
		assert(count == 1, "Pane navigation needs one attached client; use Ctrl-f h/j/k/l")
		if rows[2] then
			local listed, source = rows[2]:match("^(%d+)%s+(%S+)")
			assert(tonumber(listed) == client, "Cannot establish the active Zellij client")
			if source ~= "terminal_" .. pane then
				return nil
			end
		end
		for _, source in ipairs(query("list_panes", true)) do
			if not source.is_plugin and source.id == pane then
				if
					source.is_focused
					and not source.is_suppressed
					and not source.is_fullscreen
					and source.tab_id == tab.tab_id
					and not tab.is_fullscreen_active
				then
					return client
				end
				return nil
			end
		end
		error("The calling Zellij pane no longer exists")
	end
	local client = owner()
	if not client or owner() ~= client then
		return
	end
	local action = direction == "p" and { focus_last_pane = {} }
		or { move_focus = { direction = assert(directions[direction], "Invalid direction") } }
	coroutine.yield(action, false, client)
end

local function transport_error(err)
	return err
		and (
			err:match("^Zellij connection was lost")
			or err:match("^Cannot connect to Zellij")
			or err:match("^Zellij session socket changed")
			or err:match("^Zellij request write failed")
		)
end

function M.new(client, pane, notify)
	local backend = {}
	local closed = false
	function backend:close()
		closed = true
		client:close()
	end

	function backend:navigate(direction, complete)
		local deadline = vim.uv.hrtime() + 2000000000
		local current, worker, retried
		local function remaining_ms()
			return math.ceil((deadline - vim.uv.hrtime()) / 1000000)
		end
		local function finish(error)
			if error then
				notify(error)
			end
			if complete then
				complete(error or "ok")
			end
		end
		local step, restart
		restart = function()
			current = client
			worker = coroutine.create(function()
				navigate(pane, direction)
			end)
			step()
		end
		local function recovered(next_client, reason)
			if closed or current ~= client then
				if next_client then
					next_client:close()
				end
				finish("Zellij navigation superseded")
			elseif not next_client then
				finish(reason)
			else
				client = next_client
				current:close()
				restart()
			end
		end
		local function on_query(err, value, response)
			local budget = remaining_ms()
			if not retried and not closed and not response and budget > 0 and transport_error(err) then
				retried = true
				require("zellij-session").reconnect(budget, recovered)
				return
			end
			step(err, value)
		end
		step = function(error, output)
			if error then
				finish(error)
				return
			end
			local ok, action, query, target = coroutine.resume(worker, output)
			if not ok then
				finish(tostring(action))
				return
			end
			if coroutine.status(worker) == "dead" then
				finish()
				return
			end
			local remaining = remaining_ms()
			if closed or current ~= client then
				finish("Zellij navigation superseded")
				return
			end
			if remaining <= 0 then
				finish("Zellij navigation deadline exceeded")
				return
			end
			current:request(
				action,
				{ terminal_id = pane, client_id = target, expect_output = query, timeout_ms = remaining },
				-- Never replay focus or carry an owner across connections.
				query and on_query or step
			)
		end
		restart()
		return self
	end
	return backend
end

function M.setup()
	local options = { auto_save = "current", disable_on_zoom = false }
	if vim.env.ZELLIJ and vim.env.ZELLIJ_PANE_ID then
		local client, error = require("zellij-session").connect()
		if client then
			options.mux = M.new(client, tonumber(vim.env.ZELLIJ_PANE_ID), function(message)
				vim.notify(message, vim.log.levels.WARN)
			end)
			vim.api.nvim_create_autocmd("VimLeavePre", {
				once = true,
				callback = function()
					options.mux:close()
				end,
			})
		else
			options.mux = require("Navigator.mux.vi"):new()
			vim.notify(error, vim.log.levels.WARN)
		end
	end
	require("Navigator").setup(options)
	for key, direction in pairs({ h = "Left", j = "Down", k = "Up", l = "Right" }) do
		vim.keymap.set({ "i", "n", "x" }, "<C-" .. key .. ">", "<Cmd>Navigator" .. direction .. "<cr>", {
			noremap = true,
			silent = true,
		})
	end
end

return M

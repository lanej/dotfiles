-- Run from the repository root with Lua 5.3+ or LuaJIT.
package.path = "nvim/lua/?.lua;" .. package.path
package.loaded["zellij.protobuf"] = {
	enum = function()
		return {}
	end,
}
require("zellij-session")
local navigation = require("pane-navigation")
local lost = "Zellij connection was lost; request outcome may be unknown"
local listing = "CLIENT_ID ZELLIJ_PANE_ID RUNNING_COMMAND"

local function run(failure, persistent, expected)
	local resolutions, moves, requests, warnings = 0, 0, 0, 0
	local function new()
		local id = resolutions + 1
		return {
			close = function() end,
			request = function(_, action, options, done)
				requests = requests + 1
				if action.focus_last_pane then
					moves = moves + 1
					assert(options.client_id == id)
				end
				if requests == failure or persistent then
					done(lost)
				elseif action.list_clients then
					done(nil, listing)
				elseif action.list_tabs then
					done(nil, { { other_focused_clients = { id }, tab_id = id } })
				elseif action.list_panes then
					done(nil, { { id = 3, is_focused = true, tab_id = id } })
				else
					done(nil, "")
				end
			end,
		}
	end
	package.loaded.zellij = { new = new }
	_G.vim = {
		uv = {
			hrtime = function()
				return 0
			end,
		},
		json = {
			decode = function(x)
				return x
			end,
		},
		split = function(x)
			return { x }
		end,
		schedule = function(fn)
			fn()
		end,
		system = function(_, options, done)
			assert(options.timeout <= 2000)
			resolutions = resolutions + 1
			done({ code = 0, stdout = {} })
		end,
	}
	local result
	navigation
		.new(new(), 3, function()
			warnings = warnings + 1
		end)
		:navigate("p", function(value)
			assert(not result)
			result = value
		end)
	assert(result == expected and warnings == (expected == "ok" and 0 or 1))
	assert(resolutions == (failure == 7 and 0 or 1))
	assert(moves == (persistent and 0 or 1))
end

run(5, false, "ok")
run(1, true, lost)
run(7, false, lost)

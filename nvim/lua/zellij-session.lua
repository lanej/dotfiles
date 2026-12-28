local M = {}

local command = { "zellij-context", "socket" }

local function decode(result)
	local ok, identity = pcall(vim.json.decode, result.stdout or "")
	if result.code ~= 0 or not ok or type(identity) ~= "table" then
		local message = vim.trim(result.stderr or "")
		return nil, message ~= "" and message or "Cannot resolve Zellij session socket; run make zellij-helpers"
	end
	return identity
end

function M.connect()
	local ok, result = pcall(function()
		return vim.system(command, { text = true, timeout = 2000 }):wait()
	end)
	if not ok then
		return nil, "Cannot resolve Zellij session socket: " .. tostring(result)
	end
	local identity, err = decode(result)
	if not identity then
		return nil, err
	end
	return require("zellij").new(identity)
end

function M.resolve(timeout, done)
	local ok, err = pcall(vim.system, command, { text = true, timeout = timeout }, function(result)
		vim.schedule(function()
			done(decode(result))
		end)
	end)
	if not ok then
		done(nil, "Cannot resolve Zellij session socket: " .. tostring(err))
	end
end

return M

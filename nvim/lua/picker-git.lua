local M = {}

-- Each batch runs independent commands concurrently. Only resume on the editor thread.
local function batch(root, commands, done)
	local pending, results = vim.tbl_count(commands), {}
	for name, args in pairs(commands) do
		local cmd = vim.list_extend({ "git", "--no-optional-locks", "--literal-pathspecs", "-C", root }, args)
		vim.system(cmd, { timeout = 10000 }, function(result)
			results[name] = result
			pending = pending - 1
			if pending == 0 then
				vim.schedule(function()
					done(results)
				end)
			end
		end)
	end
end

local function status(result, scope)
	local records = vim.split(result.stdout, "\0", { plain = true, trimempty = true })
	local files, i = {}, 1
	while i <= #records do
		local xy = records[i]:sub(1, 2)
		local code = xy == "??" and " ?" or xy
		if not scope then
			code = xy:find("U") and "U" or (xy:sub(2) ~= " " and xy:sub(2) or xy:sub(1, 1))
		end
		files[records[i]:sub(4)] = code
		i = i + (xy:find("[RC]") and 2 or 1)
	end
	return files
end

local function collect(root, head, base, scope, done)
	local commands = {
		status = { "status", "--porcelain=v1", "-zu", scope and "--renames" or "--no-renames", "--", scope or "." },
	}
	if head then
		commands.diff = {
			"diff",
			"--no-ext-diff",
			"--no-textconv",
			"--numstat",
			"-z",
			scope and "--find-renames" or "--no-renames",
			base or head,
			"--",
			scope or ".",
		}
		if not scope then
			table.insert(commands.diff, 2, "--raw")
		end
	end
	-- Retain committed paths even when a working edit cancels the branch change.
	if base and base ~= head then
		commands.branch = { "diff", "--no-ext-diff", "--no-renames", "--name-status", "-z", base, head, "--" }
	end
	batch(root, commands, function(results)
		for key, result in pairs(results) do
			if result.code ~= 0 and not (scope and key == "diff") then
				vim.notify(result.stderr, vim.log.levels.ERROR)
				done(nil)
				return
			end
		end
		local files = status(results.status, scope)
		if results.branch then
			local fields = vim.split(results.branch.stdout, "\0", { plain = true, trimempty = true })
			for i = 1, #fields, 2 do
				local file = fields[i + 1]
				files[file] = files[file] or fields[i]
			end
		end
		local diff = results.diff and results.diff.stdout or ""
		local counts = require("navigation-context").line_counts(root, diff, files)
		done({ root = root, statuses = files, counts = counts, base = base, head = head, scope = scope })
	end)
end

function M.status(root, scope, done)
	collect(root, "HEAD", nil, scope, done)
end

function M.changed(directory, done)
	batch(directory, {
		root = { "rev-parse", "--show-toplevel", "--verify", "-q", "HEAD" },
		refs = {
			"for-each-ref",
			"--format=%(refname) %(objectname)",
			"refs/remotes/origin/HEAD",
			"refs/remotes/origin/main",
			"refs/remotes/origin/master",
		},
	}, function(results)
		local root, head = results.root.stdout:match("^(.-)\n(%x*)")
		if not root or results.root.code > 1 then
			vim.notify("Not in a git repository", vim.log.levels.ERROR)
			done(nil)
			return
		end
		local refs = {}
		for ref, oid in results.refs.stdout:gmatch("refs/remotes/origin/(%w+) (%x+)") do
			refs[ref] = oid
		end
		local target = refs.HEAD or refs.main or refs.master
		if head == "" then
			collect(root, nil, nil, nil, done)
		elseif not target or head == target then
			collect(root, head, target, nil, done)
		else
			batch(root, { base = { "merge-base", head, target } }, function(result)
				local base = result.base.code == 0 and vim.trim(result.base.stdout) or nil
				collect(root, head, base, nil, done)
			end)
		end
	end)
end

return M

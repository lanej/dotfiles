local function test(key, action)
	vim.keymap.set("n", key, action, { silent = true, buffer = true })
	require("dotfiles.ftplugin").undo("silent! nunmap <buffer> " .. key)
end

test("<leader>tn", ":TestLast -n<CR>")
test("<leader>tq", ":TestLast --fail-fast<CR>")
test("<leader>to", ":TestLast --only-failures<CR>")
test("<leader>tv", function()
	local previous = vim.env.VCR_RECORD
	vim.env.VCR_RECORD = "all"
	local ok, err = pcall(vim.cmd, "TestLast")
	vim.env.VCR_RECORD = previous
	if not ok then
		error(err)
	end
end)

return function()
	-- Files and persistence
	vim.opt.autoread = true
	vim.opt.encoding = "utf-8"
	vim.opt.exrc = true
	vim.opt.fileformats:append("mac")
	vim.opt.hidden = true
	vim.opt.modelines = 5
	vim.opt.backup = false
	vim.opt.swapfile = false
	vim.opt.writebackup = false
	vim.opt.undofile = true

	-- Indentation
	vim.opt.autoindent = true
	vim.opt.backspace = { "indent", "eol", "start" }
	vim.opt.expandtab = true
	vim.opt.shiftwidth = 2
	vim.opt.smarttab = true
	vim.opt.softtabstop = -1
	vim.opt.tabstop = 2

	-- Search and completion
	vim.opt.hlsearch = true
	vim.opt.ignorecase = true
	vim.opt.incsearch = true
	vim.opt.completeopt = { "menu", "menuone", "noselect", "preview", "noinsert" }
	vim.opt.magic = true
	vim.opt.smartcase = true
	vim.opt.inccommand = "nosplit" -- live replace

	-- Commands and input
	vim.opt.history = 10000
	vim.opt.shell = os.getenv("SHELL")
	vim.opt.ttimeout = true
	vim.opt.ttimeoutlen = 50
	vim.opt.updatetime = 300
	vim.cmd("set cedit=<C-v>")
	local makeflags = vim.env.MAKEFLAGS or ""
	vim.opt.makeprg = makeflags:find("-j", 1, true) and "make" or "make -j" .. vim.uv.available_parallelism()

	-- Windows and scrolling
	vim.opt.tabpagemax = 15
	vim.opt.winminheight = 1
	vim.opt.winminwidth = 1
	vim.opt.number = true
	vim.opt.laststatus = 2
	vim.opt.scrolloff = 8
	vim.opt.sidescrolloff = 15
	vim.opt.sidescroll = 1
	vim.opt.wrap = true

	-- Display
	vim.opt.cmdheight = 2
	vim.opt.cursorline = true
	vim.opt.guicursor = {
		"n-v-c:block-Cursor/lCursor",
		"i:ver100-iCursor/lCursor",
		"a:blinkon0",
	}
	vim.opt.showcmd = true
	vim.opt.showmatch = true
	vim.opt.matchtime = 2
	vim.opt.showmode = true
	vim.opt.title = true
	vim.opt.titlestring = "󰅷 %t"
	vim.opt.vb = false
	vim.opt.eb = false
	vim.opt.spell = false
	vim.opt.shortmess:append("c")
	vim.opt.shortmess:append("T")
	vim.opt.shortmess:append("a")
	vim.opt.shortmess:append("W")
	vim.opt.list = true
	vim.opt.listchars = { tab = "⇛ ", nbsp = "␣", trail = "•", precedes = "«", extends = "»" }
	vim.opt.termguicolors = true
	vim.opt.conceallevel = 0

	vim.cmd("filetype plugin indent on")
	vim.cmd("syntax enable")

	if vim.g.neovide then
		vim.g.neovide_transparency = 0.8
		vim.g.neovide_cursor_antialiasing = true
		vim.g.neovide_cursor_vfx_mode = "railgun"
		vim.g.neovide_show_border = false
	end
end

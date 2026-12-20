require("zellij-scrollback").register_filetype()

vim.filetype.add({
	filename = { [".alias"] = "sh", [".eslintrc"] = "json", [".jsonl"] = "json" },
	extension = { jsonl = "json", mdx = "mdx", typ = "typst" },
	pattern = { [".*%.dashboard%.lookml"] = "yaml" },
})

-- luacheck: globals vim
-- Export Tree-sitter structure and the highlight provenance of every
-- non-whitespace source byte. The terminal grid is joined separately, since
-- only the UI owns the effective post-precedence foreground/background.
-- Fixtures are ASCII to make byte, LSP UTF-16 and terminal-cell offsets agree.
return function(bufnr, lines, tokens)
  local parser = assert(vim.treesitter.get_parser(bufnr), "semantic contract requires a parser")
  local parsed = parser:parse()
  assert(parsed and parsed[1], "semantic contract parser returned no syntax tree")
  local tree = {}
  local function walk(node, parent)
    local sr, sc, er, ec = node:range()
    local id = #tree + 1
    tree[id] = {
      id = id, parent = parent, kind = node:type(), named = node:named(),
      range = { sr, sc, er, ec },
    }
    for child in node:iter_children() do
      walk(child, id)
    end
  end
  walk(parsed[1]:root(), nil)

  local function layers(items)
    local result = {}
    for _, item in ipairs(items or {}) do
      result[#result + 1] = {
        name = item.hl_group or item.capture or (item.opts and item.opts.hl_group) or "",
        priority = (item.opts and item.opts.priority)
          or (item.metadata and item.metadata.priority) or 0,
      }
    end
    return result
  end

  local cells = {}
  for line_index, text in ipairs(lines) do
    local row = line_index - 1
    for column = 0, #text - 1 do
      local byte = text:sub(column + 1, column + 1)
      assert(byte:byte() < 128, "semantic contract fixture must be ASCII")
      if byte:match("%S") then
        local node = vim.treesitter.get_node({
          bufnr = bufnr, pos = { row, column }, include_anonymous = true,
        })
        local path = {}
        while node do
          table.insert(path, 1, node:type())
          node = node:parent()
        end
        local inspection = vim.inspect_pos(bufnr, row, column)
        local lsp = {}
        for _, token in ipairs(tokens) do
          if token.line == row and column >= token.column
            and column < token.column + #token.text then
            lsp[#lsp + 1] = { type = token.type, modifiers = token.modifiers }
          end
        end
        local position = vim.fn.screenpos(0, line_index, column + 1)
        local screen = vim.NIL
        if position.row > 0 and position.col > 0 then
          screen = { row = position.row - 1, column = position.col - 1 }
        end
        cells[#cells + 1] = {
          row = row, column = column, byte = byte,
          node_path = path,
          treesitter = layers(inspection.treesitter),
          semantic_tokens = lsp,
          semantic_highlights = layers(inspection.semantic_tokens),
          legacy = layers(inspection.syntax),
          extmarks = layers(inspection.extmarks),
          screen = screen,
        }
      end
    end
  end
  return {
    source_lines = lines,
    source_sha256 = vim.fn.sha256(table.concat(lines, "\n") .. "\n"),
    syntax_tree = tree,
    source_cells = cells,
  }
end

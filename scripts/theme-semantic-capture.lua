-- Capture an actual server legend and full semantic token response from a
-- standalone ASCII fixture. No user's Neovim config or inlay-hint settings.
local function required(name)
  local value = vim.env[name]
  assert(value and value ~= "", "missing " .. name)
  return value
end

local function capture()
  local provider = required("SEMANTIC_PROVIDER")
  local project = required("SEMANTIC_PROJECT_DIR")
  local source = required("SEMANTIC_PROJECT_FILE")
  local binary = required("SEMANTIC_LSP_BIN")
  local output = required("SEMANTIC_OUTPUT")
  assert(vim.fn.executable(binary) == 1, "language server not executable: " .. binary)

  vim.cmd("filetype on")
  vim.cmd.cd(vim.fn.fnameescape(project))
  vim.cmd.edit(vim.fn.fnameescape(source))
  local bufnr = vim.api.nvim_get_current_buf()
  local language = vim.bo[bufnr].filetype
  assert(language == "rust" or language == "go", "unexpected filetype: " .. language)
  local client_id = vim.lsp.start({
    name = provider,
    cmd = { binary },
    root_dir = project,
  }, { bufnr = bufnr })
  assert(client_id, "failed to start " .. provider)
  local attached = vim.wait(30000, function()
    local client = vim.lsp.get_client_by_id(client_id)
    return client and client.initialized and vim.lsp.buf_is_attached(bufnr, client_id)
  end, 100)
  assert(attached, "server did not initialize/attach: " .. provider)
  local client = assert(vim.lsp.get_client_by_id(client_id))
  local advertised = assert(client.server_capabilities.semanticTokensProvider,
    "server has no semanticTokensProvider: " .. provider)
  local legend = assert(advertised.legend, "server did not advertise a semantic legend")
  assert(advertised.full, "server does not advertise full semantic tokens")

  local result
  for _ = 1, 5 do
    local response, err = client:request_sync("textDocument/semanticTokens/full", {
      textDocument = { uri = vim.uri_from_bufnr(bufnr) },
    }, 30000, bufnr)
    assert(not err, vim.inspect(err))
    assert(response and not response.err, "semanticTokens/full failed: " .. vim.inspect(response))
    result = response.result
    if result and result.data and #result.data > 0 then break end
    vim.wait(1000, function() return false end, 100)
  end
  assert(result and result.data and #result.data > 0, "server returned no semantic token data")
  local lines = vim.api.nvim_buf_get_lines(bufnr, 0, -1, false)
  local tokens = {}
  local line, start = 0, 0
  for index = 1, #result.data, 5 do
    local dl, ds, length, kind, mask = unpack(result.data, index, index + 4)
    line = line + dl
    start = (dl == 0 and start or 0) + ds
    local text = assert(lines[line + 1], "token outside fixture")
    -- The fixture deliberately contains ASCII only (LSP UTF-16 offsets == bytes).
    local modifiers = {}
    for offset, modifier in ipairs(legend.tokenModifiers) do
      if bit.band(mask, bit.lshift(1, offset - 1)) ~= 0 then
        table.insert(modifiers, modifier)
      end
    end
    table.insert(tokens, {
      line = line, column = start, text = text:sub(start + 1, start + length),
      type = assert(legend.tokenTypes[kind + 1], "invalid semantic type index"),
      modifiers = modifiers,
    })
  end
  local data = {
    provider = provider, language = language,
    version = client.server_info and client.server_info.version or "unknown",
    legend = legend, tokens = tokens,
  }
  vim.fn.writefile({ vim.json.encode(data) }, output)
end

local ok, err = pcall(capture)
if not ok then
  vim.api.nvim_err_writeln("semantic capture: " .. tostring(err))
  vim.cmd("cquit 1")
else
  vim.cmd("qa!")
end

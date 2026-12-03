; extends

((command_name (word) @keyword.exit)
  (#eq? @keyword.exit "return")
  (#set! priority 130))

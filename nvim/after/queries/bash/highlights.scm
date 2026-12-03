; extends

((command_name (word) @keyword.exit)
  (#eq? @keyword.exit "return")
  (#set! priority 130))

((command_name (word) @keyword.repeat)
  (#any-of? @keyword.repeat "break" "continue")
  (#set! priority 130))

(simple_expansion
  "$" @punctuation.reference
  (#set! priority 130))

(expansion
  ["${" "}"] @punctuation.reference
  (#set! priority 130))

(command_substitution
  ["$(" ")"] @punctuation.interpolation
  (#set! priority 130))

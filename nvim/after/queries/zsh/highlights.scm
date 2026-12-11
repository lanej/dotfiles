; extends

((command_name (word) @keyword.exit)
  (#eq? @keyword.exit "return")
  (#set! priority 130))

((command_name (word) @keyword.repeat)
  (#any-of? @keyword.repeat "break" "continue")
  (#set! priority 130))

(variable_ref
  "$" @punctuation.reference
  (simple_variable_name) @variable.reference
  (#set! priority 130))

(expansion
  ["${" "}"] @punctuation.reference
  (#set! priority 130))

; All Zsh name fields with this node type are parameter expansions.
(_ name: (simple_variable_name) @variable.reference
  (#set! priority 130))

(command_substitution
  ["$(" ")"] @punctuation.interpolation
  (#set! priority 130))

(variable_assignment
  name: (variable_name) @variable.reference
  (#set! priority 130))

(declaration_command
  argument: (word) @variable.reference
  (#lua-match? @variable.reference "^[%a_][%w_]*$")
  (#set! priority 130))

(expansion_default
  name: (special_variable_name) @variable.reference
  (#lua-match? @variable.reference "^%d+$")
  (#set! priority 130))

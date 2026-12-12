; extends

((command_name (word) @keyword.exit)
  (#eq? @keyword.exit "return")
  (#set! priority 130))

((command_name (word) @keyword.repeat)
  (#any-of? @keyword.repeat "break" "continue")
  (#set! priority 130))

(variable_ref
  "$" @punctuation.reference
  (#set! priority 130))

(variable_ref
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

; Bare identifiers inside arithmetic are references. The same words in
; command arguments and [[ string comparisons ]] are ordinary text.
((word) @variable.reference
  (#has-parent? @variable.reference arithmetic_expansion binary_expression unary_expression postfix_expression ternary_expression parenthesized_expression)
  (#has-ancestor? @variable.reference arithmetic_expansion)
  (#lua-match? @variable.reference "^[%a_][%w_]*$")
  (#set! priority 130))

((special_variable_name) @variable.reference
  (#lua-match? @variable.reference "^%d+$")
  (#set! priority 130))

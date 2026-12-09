; extends

("return" @keyword.exit
  (#set! priority 130))

((boolean_literal) @boolean.true
  (#eq? @boolean.true "true"))

((boolean_literal) @boolean.false
  (#eq? @boolean.false "false"))

; Restrict built-in enum constructors to the callee position, not an
; arbitrary variable or a declaration spelled `Ok` or `Err`.
((call_expression function: (identifier) @constructor)
  (#any-of? @constructor "Some" "Ok" "Err")
  (#set! priority 150))

((lifetime) @type.lifetime
  (#set! priority 130))

[
  "=>"
  "_"
] @operator

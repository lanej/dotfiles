; extends

(true) @boolean.true
(false) @boolean.false
(null) @constant.null

; Keep exits distinct from yield and exception-handling structure, including
; when an LSP supplies a generic keyword token at priority 125.
(["return" "throw"] @keyword.exit
  (#set! priority 130))

(template_substitution
  ["${" "}"] @punctuation.interpolation
  (#set! priority 130))

; Object shorthand is also a variable reference to the language server.
; Keep destructuring bindings and computed key expressions separate.
((shorthand_property_identifier) @variable.member
  (#set! priority 130))

(pair
  key: (string) @variable.member
  (#set! priority 130))

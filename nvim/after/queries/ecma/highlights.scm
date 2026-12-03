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

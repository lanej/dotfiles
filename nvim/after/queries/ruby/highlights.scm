; extends

; A receiver such as ENV.fetch and names containing digits also match
; upstream type patterns. Keep the same value role as ENV["KEY"].
((constant) @constant
  (#lua-match? @constant "^[A-Z][A-Z%d_]*$")
  (#not-has-parent? @constant class module superclass)
  (#set! priority 130))

(true) @boolean.true
(false) @boolean.false
(nil) @constant.null

("return" @keyword.exit
  (#set! priority 130))

((call
  !receiver
  method: (identifier) @keyword.exit)
  (#any-of? @keyword.exit "raise" "throw")
  (#set! priority 130))

(interpolation
  ["#{" "}"] @punctuation.interpolation
  (#set! priority 130))

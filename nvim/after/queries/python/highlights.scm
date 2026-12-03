; extends

(true) @boolean.true
(false) @boolean.false
(none) @constant.null

(["return" "raise"] @keyword.exit
  (#set! priority 130))

(interpolation
  ["{" "}"] @punctuation.interpolation
  (#set! priority 130))

(format_expression
  ["{" "}"] @punctuation.interpolation
  (#set! priority 130))

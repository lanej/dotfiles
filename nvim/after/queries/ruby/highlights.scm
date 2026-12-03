; extends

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

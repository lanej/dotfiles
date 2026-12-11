; extends

(true) @boolean.true
(false) @boolean.false
(nil) @constant.null

("return" @keyword.exit
  (#set! priority 130))

; An identifier key in an explicit map literal is a value, not a field.
(composite_literal
  type: (map_type)
  body: (literal_value
    (keyed_element
      .
      (literal_element (identifier) @variable)))
  (#set! priority 110))

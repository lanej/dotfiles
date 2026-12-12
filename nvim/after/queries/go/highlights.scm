; extends

(true) @boolean.true
(false) @boolean.false
(nil) @constant.null

("return" @keyword.exit
  (#set! priority 130))

; Explicit collection literals use expressions as keys or indices.
(composite_literal
  type: [(map_type) (slice_type) (array_type) (implicit_length_array_type)]
  body: (literal_value
    (keyed_element
      key: (literal_element (identifier) @variable)))
  (#set! priority 110))

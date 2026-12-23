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

(import_spec
  path: [
    (interpreted_string_literal (interpreted_string_literal_content) @module)
    (raw_string_literal (raw_string_literal_content) @module)
  ]
  (#set! priority 130))

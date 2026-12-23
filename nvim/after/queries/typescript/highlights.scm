; extends

(template_type
  ["${" "}"] @punctuation.interpolation
  (#set! priority 130))

(type_annotation ":" @operator)

(union_type "|" @operator)

(property_signature
  name: (string) @variable.member
  (#set! priority 130))

(import_statement
  source: (string (string_fragment) @module)
  (#set! priority 130))

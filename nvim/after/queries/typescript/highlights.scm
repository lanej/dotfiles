; extends

(template_type
  ["${" "}"] @punctuation.interpolation
  (#set! priority 130))

(type_annotation ":" @operator)

(union_type "|" @operator)

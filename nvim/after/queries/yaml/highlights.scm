; extends

((boolean_scalar) @boolean.true
  (#any-of? @boolean.true "true" "True" "TRUE"))

((boolean_scalar) @boolean.false
  (#any-of? @boolean.false "false" "False" "FALSE"))

(null_scalar) @constant.null

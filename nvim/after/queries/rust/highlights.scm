; extends

("return" @keyword.exit
  (#set! priority 130))

((boolean_literal) @boolean.true
  (#eq? @boolean.true "true"))

((boolean_literal) @boolean.false
  (#eq? @boolean.false "false"))

((identifier) @constructor
  (#any-of? @constructor "Some" "Ok" "Err")
  (#set! priority 105))

((lifetime) @type.lifetime
  (#set! priority 130))

[
  "=>"
  "_"
] @operator

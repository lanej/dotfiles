; extends

("return" @keyword.exit
  (#set! priority 130))

; Branch identity must outrank the coarse rust-analyzer keyword+controlFlow
; LSP classification without overwriting returns or ordinary keywords.
(["if" "else" "match"] @keyword.branch
  (#set! priority 150))

; The upstream Rust grammar gives variants the same capture as constants.
(enum_variant name: (identifier) @constructor)

((scoped_identifier
  path: (identifier) @_enum
  name: (identifier) @constructor)
  (#lua-match? @_enum "^[A-Z]")
  (#lua-match? @constructor "^[A-Z].*[a-z]"))

; Only the terminating macro invocation, not other macros or a matching name
; in comments/strings, receives abort/severity ink.
((macro_invocation
   macro: (identifier) @function.macro.abort
   "!" @punctuation.macro.abort)
  (#eq? @function.macro.abort "panic")
  (#set! priority 150))

((boolean_literal) @boolean.true
  (#eq? @boolean.true "true"))

((boolean_literal) @boolean.false
  (#eq? @boolean.false "false"))

; Restrict built-in enum constructors to the callee position, not an
; arbitrary variable or a declaration spelled `Ok` or `Err`.
((call_expression function: (identifier) @constructor)
  (#any-of? @constructor "Some" "Ok" "Err")
  (#set! priority 150))

; Returned Result constructors carry the same exit color as `return`.
((call_expression function: (identifier) @keyword.exit) @_result_call
  (#any-of? @keyword.exit "Ok" "Err")
  (#rust-return-position? @_result_call)
  (#set! priority 151))

((call_expression
   function: (scoped_identifier path: (_) @_result_path name: (identifier) @keyword.exit)) @_result_call
  (#any-of? @keyword.exit "Ok" "Err")
  (#any-of? @_result_path "Result" "std::result::Result" "core::result::Result")
  (#rust-return-position? @_result_call)
  (#set! priority 151))

; An enum variant in a match pattern is not a call expression. Preserve its
; variant identity without matching unrelated variables named Ok or Err.
((tuple_struct_pattern type: (identifier) @constructor)
  (#any-of? @constructor "Some" "Ok" "Err")
  (#set! priority 150))

((lifetime) @type.lifetime
  (#set! priority 130))

[
  "=>"
  "_"
] @operator

; Leave the marker muted. Injected Markdown can refine the prose.
(doc_comment) @comment.prose

((doc_comment) @comment.heading
  (#lua-match? @comment.heading "^%s*#+%s")
  (#set! priority 105))

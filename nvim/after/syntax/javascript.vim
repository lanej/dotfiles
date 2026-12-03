" Native legacy groups also include reserved method and field names.
" Preserve their ordinary keyword styling; precise exits require Tree-sitter.

" Delimiters change interpretation; the embedded expression keeps its own roles.
syntax clear javaScriptEmbed
syntax region javaScriptEmbed matchgroup=DotfilesSyntaxInterpolation start=+${+ end=+}+ contains=@javaScriptEmbededExpr

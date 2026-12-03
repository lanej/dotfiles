" Split native keyword groups so property access and labels retain their color.
syntax clear javaScriptStatement javaScriptException
syntax keyword javaScriptStatement with await yield
syntax keyword javaScriptException try catch finally
syntax match DotfilesSyntaxExit "\%(\.\s*\)\@<!\<\%(return\|throw\)\>\%(\s*:\)\@!"
highlight default link DotfilesSyntaxExit Statement

" Delimiters change interpretation; the embedded expression keeps its own roles.
syntax clear javaScriptEmbed
syntax region javaScriptEmbed matchgroup=DotfilesSyntaxInterpolation start=+${+ end=+}+ contains=@javaScriptEmbededExpr

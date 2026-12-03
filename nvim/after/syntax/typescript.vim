" Preserve native statement containment and value parsing.
syntax keyword DotfilesSyntaxExit return throw contained skipwhite nextgroup=@typescriptValue containedin=typescriptBlock
syntax cluster typescriptStatement add=DotfilesSyntaxExit
highlight default link DotfilesSyntaxExit Statement

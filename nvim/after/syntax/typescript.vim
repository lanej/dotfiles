" Preserve native statement containment and value parsing.
syntax keyword DotfilesSyntaxExit return throw contained skipwhite nextgroup=@typescriptValue containedin=typescriptBlock
syntax cluster typescriptStatement add=DotfilesSyntaxExit
highlight default link DotfilesSyntaxExit Statement

syntax keyword DotfilesTypescriptTrue true nextgroup=@typescriptSymbols skipwhite skipempty
syntax cluster typescriptPrimitive add=DotfilesTypescriptTrue
syntax cluster typescriptEventTypes add=DotfilesTypescriptTrue

" Native dot-notation containment keeps these names out of strings and comments.
syntax match DotfilesTypescriptCall /\K\k*\ze\s*(/ contained containedin=typescriptProp

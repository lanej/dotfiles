syntax keyword DotfilesSyntaxExit return raise
highlight default link DotfilesSyntaxExit Statement

syntax keyword DotfilesPythonTrue True
syntax keyword DotfilesPythonFalse False
syntax keyword DotfilesPythonNull None
syntax match DotfilesPythonCall /\<\h\w*\ze\s*(/ containedin=pythonAttribute

" A member named int or list is not the builtin type. Keep native attribute containment.
if !exists('python_no_builtin_highlight')
  syntax keyword DotfilesPythonBuiltinType bool bytearray bytes complex dict float frozenset int list memoryview object range set slice str tuple
  syntax match DotfilesPythonBuiltinType /\<type\>/
  " Only an alias statement can introduce a type name. In 'if type in ...',
  " even a later subscript and comparison must leave 'in' as an operator.
  syntax match pythonStatement /\v%(^|[;:])\s*\zstype\ze\s+\h\w*\s*%(\[.*\]\s*)?[=][^=]/ nextgroup=pythonType skipwhite
  syntax clear pythonAttribute
  syntax match pythonAttribute /\.\h\w*/hs=s+1 contains=ALLBUT,pythonBuiltin,pythonClass,pythonFunction,pythonType,pythonAsync,DotfilesPythonBuiltinType transparent
endif

" Single-line parameter annotations before any default expression have an
" unambiguous type context. Calls retain callable names and ordinary arguments.
" Do not classify dictionary values or slice bounds.
syntax match DotfilesPythonType /\%(\<def\s\+\h\w*\s*([^=()#{}"']*:\s*\)\@<=\h\w*\%(\.\h\w*\)*\>\%(\s*[.(]\)\@!/ contains=DotfilesPythonTypeDelimiter
syntax match DotfilesPythonType /\%()\s*->\s*\)\@<=\h\w*\%(\.\h\w*\)*\>\%(\s*[.(]\)\@!/ contains=DotfilesPythonTypeDelimiter
syntax match DotfilesPythonTypeDelimiter /\./ contained

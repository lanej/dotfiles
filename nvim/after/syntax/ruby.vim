syntax match DotfilesSyntaxExit "\%#=1\<return\>"
" Preserve receivers, symbols, and assignment targets.
syntax match DotfilesSyntaxExit "\%#=1\%(\.\|::\)\@<!\<\%(raise\|throw\)\>\%(:\|\s*=\)\@!"
highlight default link DotfilesSyntaxExit Statement

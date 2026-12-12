" With 'function name()', the native function-name span includes its suffix.
syntax match DotfilesZshFunctionParens /()\ze\%(\s\|$\)/ contained containedin=zshKSHFunction
highlight default link DotfilesZshFunctionParens Delimiter

" Match simple named references wherever native $name is allowed. The
" broader zshDeref group also contains expansion operators such as $#.
syntax cluster zshDerefs add=DotfilesShellReference
syntax match DotfilesShellReference /\$\h\w*/
syntax match DotfilesShellReference /\${\h\w*}/

" Give the first local binding the same role with or without an initializer.
" Stay within native declaration syntax; do not color command arguments.
syntax keyword zshTypes local nextgroup=DotfilesZshLocalOption,DotfilesZshLocalName skipwhite
syntax match DotfilesZshLocalOption /[-+]\a\+/ contained nextgroup=DotfilesZshLocalOption,DotfilesZshLocalName skipwhite
syntax match DotfilesZshLocalName /\h\w*/ contained

" Unmodified simple references are handled above. Match the parameter name
" inside indexed, length and default-value expansions, not their modifier.
syntax match DotfilesZshModifiedReference /\%(\${#\?\)\@<=\%(\h\w*\|\d\+\)\ze[[:punct:]]/ contained containedin=zshSubst,zshSubstQuoted

" The (q) quoting flag belongs to the expansion, not the referenced name.
" Restrict the name match to the native parameter-substitution regions.
syntax match DotfilesZshFlaggedReference /\%(\${(\a\+)\)\@<=\h\w*/ contained containedin=zshSubst,zshSubstQuoted

if &l:filetype ==# 'zsh'
  " The native zshSubstDelim also marks arithmetic and parameter expansion.
  " Reuse the native command region and its standalone top-level contents,
  " splitting off only its delimiters. Embedded syntax uses its host cluster.
  syntax region zshSubst matchgroup=DotfilesSyntaxInterpolation transparent start=/\$((\@!/ skip=/\\)/ end=/)/ contains=TOP fold
  syntax region zshSubstQuoted matchgroup=DotfilesSyntaxInterpolation transparent start=/\$((\@!/ skip=/\\)/ end=/)/ contains=TOP fold
endif

highlight default link DotfilesShellReference Identifier
highlight default link DotfilesZshLocalOption Delimiter
highlight default link DotfilesZshLocalName DotfilesShellReference
highlight default link DotfilesZshModifiedReference DotfilesShellReference
highlight default link DotfilesZshFlaggedReference DotfilesShellReference
highlight default link DotfilesSyntaxInterpolation Delimiter

if &l:filetype ==# 'zsh'
  lua require('shell-command-position').attach()
endif

" Markdown includes sh.vim for the configured Bash fence, without a shebang.
if exists('b:is_bash') || &l:filetype ==# 'markdown'
  " Give only the native $(...) region its own matchgroup. shCmdSubRegion
  " also covers an ordinary subshell; a global link would recolor that too.
  syntax region shCommandSub matchgroup=DotfilesSyntaxInterpolation start=/\$((\@!/ skip=/\\\\\|\\./ end=/)/ contains=@shCommandSubList
  " Preserve the native grammar for modifiers, patterns and array subscripts.
  syntax region shDeref matchgroup=DotfilesShellReference start=/\${\ze\h\w*}/ end=/}/ contains=shDerefVar nextgroup=shSpecialStart
else
  syntax keyword DotfilesSyntaxExit return
  syntax cluster shCommandSubList add=DotfilesSyntaxExit
  syntax cluster shArithParenList add=DotfilesSyntaxExit
  syntax cluster shPPSLeftList add=DotfilesSyntaxExit
  highlight default link DotfilesSyntaxExit Statement
endif

highlight default link DotfilesShellReference Identifier
highlight default link DotfilesSyntaxInterpolation Delimiter

if &l:filetype ==# 'sh' && exists('b:is_bash')
  lua require('shell-command-position').attach()
endif

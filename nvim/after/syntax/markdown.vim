" A header must contain a pipe and be followed by a Markdown delimiter row.
" Keep separators and inline formatting independent of the header foreground.
syntax match DotfilesMarkdownTableHeader /^\s*\zs.*|.*\ze\n\s*\%([^\n]*|\)\@=|\=\s*:\=-\+:\=\s*\%(|\s*:\=-\+:\=\s*\)*|\=\s*$/ contains=@markdownInline,DotfilesMarkdownTablePipe
syntax match DotfilesMarkdownTablePipe /|/ contained
highlight default link DotfilesMarkdownTableHeader Title
highlight default link DotfilesMarkdownTablePipe Normal

if &l:filetype ==# 'markdown'
  lua require('shell-command-position').attach()
endif

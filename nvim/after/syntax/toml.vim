" Section delimiters and dots remain punctuation; quoted names keep the section role.
syntax clear tomlTable tomlTableArray
syntax region tomlTable oneline matchgroup=DotfilesTomlTableDelimiter start=/^\s*\[\ze[^\[]/ end=/\]/ contains=tomlDotInKey,DotfilesTomlTableQuoted,DotfilesTomlTableLiteral
syntax region tomlTableArray oneline matchgroup=DotfilesTomlTableDelimiter start=/^\s*\[\[/ end=/\]\]/ contains=tomlDotInKey,DotfilesTomlTableQuoted,DotfilesTomlTableLiteral
syntax region DotfilesTomlTableQuoted contained transparent start=/"/ skip=/\\./ end=/"/ contains=tomlEscape
syntax region DotfilesTomlTableLiteral contained transparent start=/'/ end=/'/

syntax match DotfilesTomlTrue /\<true\>/ containedin=tomlBoolean
syntax cluster tomlValue add=DotfilesTomlTrue

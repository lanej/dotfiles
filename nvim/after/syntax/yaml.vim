" Reuse native key containment so quoted scalar values retain their string role.
syntax region DotfilesYamlQuotedKey contained start=/"/ skip=/\\./ end=/"/ contains=yamlEscape containedin=yamlBlockMappingKeyString
syntax region DotfilesYamlQuotedKey contained start=/'/ skip=/''/ end=/'/ contains=yamlSingleEscape containedin=yamlBlockMappingKeyString

" Literals must occupy a whole scalar. Native contained keywords also match
" the words inside plain string values such as `true false null`.
silent! syntax clear yamlBool yamlNull
let s:scalar_start = '\%(\%(^\s*\|\%(:\|,\|\[\|{\)\s*\|[-?]\s\+\)\%([&!]\S\+\s\+\)*\)\@<='
let s:scalar_end = '\ze\%(\s*$\|\s\+#\)'
let s:flow_end = '\ze\%(\s*$\|\s*[,}\]]\|\s\+#\)'
if index(['json', 'core', 'pyyaml'], b:yaml_schema) >= 0
  let s:true = '\<true\>'
  let s:false = '\<false\>'
  let s:null = '\<null\>'
  if b:yaml_schema ==# 'core' || b:yaml_schema ==# 'pyyaml'
    let s:true = '\<\%(true\|True\|TRUE\)\>'
    let s:false = '\<\%(false\|False\|FALSE\)\>'
    let s:null = '\%(\<\%(null\|Null\|NULL\)\>\|\~\)'
  endif
  if b:yaml_schema ==# 'pyyaml'
    let s:true = '\<\%(true\|True\|TRUE\|yes\|Yes\|YES\|on\|On\|ON\)\>'
    let s:false = '\<\%(false\|False\|FALSE\|no\|No\|NO\|off\|Off\|OFF\)\>'
  endif
  execute 'syntax match DotfilesYamlTrue /' . s:scalar_start . s:true . s:scalar_end . '/'
  execute 'syntax match yamlBool /' . s:scalar_start . s:false . s:scalar_end . '/'
  execute 'syntax match yamlNull /' . s:scalar_start . s:null . s:scalar_end . '/'
  execute 'syntax match DotfilesYamlFlowTrue /' . s:scalar_start . s:true . s:flow_end . '/ contained'
  execute 'syntax match DotfilesYamlFlowFalse /' . s:scalar_start . s:false . s:flow_end . '/ contained'
  execute 'syntax match DotfilesYamlFlowNull /' . s:scalar_start . s:null . s:flow_end . '/ contained'
endif
syntax cluster yamlConstant add=DotfilesYamlTrue
unlet! s:scalar_start s:scalar_end s:flow_end s:true s:false s:null

" Commas and closing brackets terminate values only inside native flow containers.
syntax cluster DotfilesYamlFlowScalars contains=DotfilesYamlFlowTrue,DotfilesYamlFlowFalse,DotfilesYamlFlowNull
syntax clear yamlFlowMapping yamlFlowCollection yamlFlowMappingDelimiter
syntax region yamlFlowMapping matchgroup=yamlFlowIndicator start=/{\@<!{{\@!/ end=/}/ contains=@yamlFlowNode,@DotfilesYamlFlowScalars
syntax region yamlFlowCollection matchgroup=yamlFlowIndicator start=/\[/ end=/\]/ contains=@yamlFlowNode,@DotfilesYamlFlowScalars
syntax match yamlFlowMappingDelimiter /:/ contained nextgroup=@yamlFlowNode,@DotfilesYamlFlowScalars skipwhite

" The native reference groups include the marker; only the name is a reference.
syntax match DotfilesYamlReferenceMarker /\%(^\|\s\|[[{,:?-]\)\@<=[&*]/ contained containedin=yamlAnchor,yamlAlias

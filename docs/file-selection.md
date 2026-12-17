# File selection

Shell and Neovim searches use smart case: lowercase queries ignore case, while queries containing uppercase letters respect case.

File selection uses fzf in the shell and FzfLua in Neovim. A standalone Python helper stores usage in `$XDG_STATE_HOME/dotfiles/file-history.sqlite3`, defaulting to `~/.local/state/dotfiles/file-history.sqlite3`. It uses Python's standard SQLite library and needs no editor plugin, headless editor, or background service. Concurrent shell and editor processes share transactional updates. Each selection or file visit adds one point; scores decay with a 30-day half-life.

Candidates are ordered by frequency/recency, then fewer directory levels, then shorter paths. fzf still ranks by fuzzy match quality first and uses that candidate order when match scores tie. An empty query shows usage-ranked files. Depth is measured relative to the search directory. Generic piped fzf input retains its shorter-match tie-break rather than assuming every input line is a file path.

## Shell

Ctrl-T and the Ctrl-O file picker search the current directory's files. Pressing Enter records the selected files and inserts their paths into the command line. Ctrl-O retains its hidden/ignored-file toggle. Cancellation records nothing.

`frec` searches previously used files across projects and prints the selected absolute paths. It records accepted selections. For example, `nvim "$(frec)"` opens a single selected file; if you cancel, no file visit is recorded. Global search includes only existing previously used files, so it does not scan the entire filesystem. It finds files outside the current working directory and excludes deleted files from its results.

Shell ranking and recording require Python 3, supplied by bootstrap. Without Python, shell Ctrl-T and Ctrl-O fall back to ordinary `fd` candidates.

## Neovim

`<leader>ff` searches current-directory files, `<leader>fr` searches from the current file's directory, and `<leader>gf` searches tracked files from the repository root. `<leader>fc` opens the global frequently/recently used file picker. File visits are also recorded when entering ordinary file buffers, so opening files outside the picker teaches the same shared history. Updates are batched and flushed before opening a picker or exiting Neovim.

In `<leader>ff` and `<leader>fr`, Workspace is the default. Ctrl-G cycles **Workspace → Files + Hidden → Files → Workspace**, retaining the query and search directory. Files and Files + Hidden respect ignore rules. Workspace combines ordinary, non-hidden files with untracked and ignored Git worktree artifacts, deduplicates candidates and ranks them together. Tracked hidden files are absent from Workspace; Files + Hidden exposes those permitted by the ignore rules. Workspace excludes common dependency trees, build outputs, caches and Git metadata from both sources even when not ignored by the project. Outside Git, Workspace falls back to ordinary files with the same noise exclusions. `<leader>fa` opens the artifact-only scope directly, and Ctrl-G returns to Workspace; artifact-only is not part of the default cycle. Outside Git, artifact-only is empty and reports why. In Oil and nvim-tree, `<leader>ff` and `<leader>fa` open the same picker scoped to the browsed directory or selected node's directory; the browser's native listing and editing behavior are unchanged. The local pickers show the shared Git status glyphs and right-aligned addition/removal counts against the branch point (HEAD when no upstream is available). Ignored files have no Git decoration; narrow panes prioritize paths. Matching and history ranking use file paths, not Git metadata, and the preview uses Neovim’s native syntax highlighting. The pointer indicates the selected row without filling its background. FzfLua file-opening actions, Ctrl-H preview toggle, and Ctrl-F fullscreen toggle remain available. Long paths keep their filename end visible in narrow pickers. Other Neovim searches and specialized review/status pickers continue to use their existing FzfLua providers.

### Picker modes

**Workspace** — ordinary files plus ignored and untracked worktree artifacts.

![Workspace picker showing source files, worktree artifacts, Git line counts and a syntax-highlighted preview](images/nvim-file-picker/workspace.png)

**Files + Hidden** — includes hidden files allowed by the ignore rules.

![Files plus Hidden picker showing hidden configuration files](images/nvim-file-picker/files-hidden.png)

**Files** — ordinary files allowed by the ignore rules.

![Files picker showing ordinary source and documentation files](images/nvim-file-picker/files.png)

## Verification

Run `python3 scripts/test-nvim-file-picker.py --check history` for standalone history, concurrency, decay, global lookup, real shell acceptance, cancellation and safe filename forwarding. It uses Python, fd, fzf and Zsh. Run `python3 scripts/test-nvim-file-picker.py --check editor` for the mapped Neovim picker, file visits, shared shell ranking, Git-root scope and narrow global lookup. The editor check adds installed Neovim, FzfLua, devicons, Oil and nvim-tree. Both checks use disposable configuration and history directories. Omit `--check` to run both.

CI setup helpers live under `.github/scripts/`. `make shellcheck` includes the shared tool installer. Run `uvx --from ruff==0.17.5 ruff check --isolated .github/scripts/prepare-file-selection-plugins.py` to lint the editor fixture setup independently of GitHub Actions.

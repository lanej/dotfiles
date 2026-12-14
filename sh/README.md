# Shell configuration

Bash and Zsh share environment setup and command shortcuts. Edit the tracked files in this checkout. `make shell` links the shared files and Bash entrypoints, and `make zsh-config` links the Zsh entrypoints.

## Where to make changes

| Responsibility | File |
| --- | --- |
| Shared environment, runtime paths, SSH agent, editor and theme | [profile](profile) |
| Alias module loading | [alias](alias) |
| General shortcuts, terminal aliases and SSH helpers | [interactive/core.sh](interactive/core.sh) |
| Eza, Lumis, Glow, clipboard and display settings | [interactive/display.sh](interactive/display.sh) |
| File and process pickers, directory and worktree jumps | [interactive/pickers.sh](interactive/pickers.sh) |
| Ruby, testing, version increments and Cargo helpers | [interactive/development.sh](interactive/development.sh) |
| Git history, branches, tags and GitHub cloning | [interactive/git.sh](interactive/git.sh) |
| Phabricator and EasyPost troubleshooting | [interactive/work.sh](interactive/work.sh) |
| Copilot, Claude and Codex commands | [interactive/agents.sh](interactive/agents.sh) |
| Shared SSH launchers and picker preview sizing | [functions](functions) |
| Incoming SSH session hook | [ssh-rc](ssh-rc) |
| Environment for every Zsh invocation | [../zsh/zshenv](../zsh/zshenv) |
| Zsh options, key bindings and plugin order | [../zsh/zshrc](../zsh/zshrc) |
| Zsh picker widgets, completion and prompt selection | [../zsh/interactive](../zsh/interactive) |
| Bash interactive setup | [../bash/bashrc](../bash/bashrc) |
| Bash login setup | [../bash/bashprofile](../bash/bashprofile) |
| Zsh login-only NVM fallback | [../zsh/zlogin](../zsh/zlogin) |

The alias entrypoint loads modules in an explicit order. Display aliases load before the later functions because Bash and Zsh expand aliases while reading function definitions. Modules are found relative to the sourced checkout, following installed symlinks. A copied `~/.alias` uses the checkout at `~/.files`.

## Startup order

- **Interactive Zsh** reads `zshenv`, then `zshrc`. The rc loads the shared profile before tool integrations and loads aliases after prompt setup. A login shell subsequently reads `zlogin`.
- **Bash login** reads `bashprofile`, which loads `bashrc`, login prompt and directory history, the shared profile, and aliases in that order.
- **Interactive Bash without login** reads `bashrc`, which supplies its command paths, tool integrations and generated theme.
- **Noninteractive Zsh** reads `zshenv`, including the remote approval endpoint and SSH-agent path.

The installer also links `bash/bashenv` to `~/.bashenv`. Bash reads that file for noninteractive invocations when `BASH_ENV` selects it. `sh/rc` and `bash/homebrew.profile` are older standalone configurations with no callers in the current repository.

## Checks

Run `make zsh-lint` for native parsing and semantic lint across the installed Zsh configuration, shared modules, generated theme fragments and bundled plugin entrypoints. Initialize the autosuggestions submodule with `git submodule update --init -- zsh/zsh-autosuggestions` on a fresh clone. The target uses Zsh, Python 3.11+ and Go to run the catalog-pinned linter. Warnings and errors fail the check. Relevant pull requests and pushes to `master` run the same target.

Run native syntax checks for shared and Bash files with `bash scripts/make/shell-syntax.sh "$PWD"` from the repository root. The directory-picker suite exercises the shared commands through Bash and Zsh. The startup suite covers Zsh entrypoints, optional tools, prompt rendering and copied configuration files.

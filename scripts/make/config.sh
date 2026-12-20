#!/usr/bin/env bash
# Install configuration for the named Make target.
set -euo pipefail

target=$1
dotfiles=$2
setup_home=$3
uv=$4
os=$5
make_scripts=${BASH_SOURCE[0]%/*}

check_command() {
    bash "$make_scripts/require.sh" command "$1"
}

check_os() {
    bash "$make_scripts/require.sh" os "$1" "$os" "$target"
}

# WHY: Native consumers share committed artifacts without a startup generator.
link_theme() {
    mkdir -p "$setup_home/.config/dotfiles"
    if [[ -e "$setup_home/.config/dotfiles/theme" && ! -L "$setup_home/.config/dotfiles/theme" ]]; then
        printf '%s\n' "Theme path is not a managed link: $setup_home/.config/dotfiles/theme" >&2
        exit 1
    fi
    ln -fns "$dotfiles/design-system/generated" "$setup_home/.config/dotfiles/theme"
}

case "$target" in
    shell|tmux-config|zellij-config|vim-config|kitty-config|git|wezterm|claude-config)
        link_theme
        ;;
esac

case "$target" in
    theme-cache|delta-theme)
        # Configuration may run before the selected tools are installed.
        if [[ $target == delta-theme ]] && ! command -v bat >/dev/null; then
            printf '%s\n' 'Skipping the Delta syntax cache until Bat is installed.'
            exit 0
        fi
        check_command bat
        # Delta reads the XDG cache even when a standalone Bat uses another path.
        unset BAT_CACHE_PATH
        bat cache --build --source "$dotfiles/bat"
        ;;
    pi-config|firstmate-retire)
        node "$dotfiles/scripts/retire-firstmate.mjs" "$setup_home"
        ;;
    dev)
        mkdir -p "${setup_home}/src"
        ;;
    source-code-config)
        source_code_root=$6
        if [[ ! -f "$source_code_root/bin/source-code" || ! -x "$source_code_root/bin/source-code" ||
            ! -f "$source_code_root/bin/repo-bootstrap" || ! -x "$source_code_root/bin/repo-bootstrap" ||
            ! -f "$source_code_root/ai/skills/source-code-versions.json" ]]; then
            printf 'Source Code checkout is incomplete: %s\n' "$source_code_root" >&2
            exit 1
        fi
        for name in source-code repo-bootstrap source-code-worktree-hook; do
            destination="$setup_home/.local/bin/$name"
            if [[ -e "$destination" && ! -L "$destination" ]]; then
                printf 'Preserving existing Source Code command: %s\n' "$destination" >&2
                exit 1
            fi
        done
        mkdir -p "$setup_home/.local/bin"
        ln -fns "$dotfiles/bin/source-code-worktree-hook" "$setup_home/.local/bin/source-code-worktree-hook"
        ln -fns "$source_code_root/bin/source-code" "$setup_home/.local/bin/source-code"
        ln -fns "$source_code_root/bin/repo-bootstrap" "$setup_home/.local/bin/repo-bootstrap"
        mkdir -p "$setup_home/.config/dotfiles"
        source_code_config="$setup_home/.config/dotfiles/source-code.gitconfig"
        git config --file "$source_code_config" --replace-all hook.source-code-worktree.enabled true
        git config --file "$source_code_config" --replace-all hook.source-code-checkout.enabled false
        ;;
    shell)
        mkdir -p "${setup_home}/.local/bin"
        for source in "${dotfiles}"/bin/*; do
            case "${source##*/}" in
                ep-direnv) ;;
                *) ln -fs "$source" "${setup_home}/.local/bin/" ;;
            esac
        done
        # Preserve existing login hooks; they may own required host setup.
        if [ ! -e "$setup_home/.ssh/rc" ] && [ ! -L "$setup_home/.ssh/rc" ]; then
            (umask 077; mkdir -p "$setup_home/.ssh")
            ln -s "$dotfiles/sh/ssh-rc" "$setup_home/.ssh/rc"
        elif [ "$(readlink "$setup_home/.ssh/rc" || true)" != "$dotfiles/sh/ssh-rc" ]; then
            printf 'Existing ~/.ssh/rc preserved; add "%s/.local/bin/zellij-agent" publish-login to enable stable forwarded agents.\n' "$setup_home" >&2
        fi
        ln -fs "${dotfiles}/sh/alias" "${setup_home}/.alias"
        ln -fs "${dotfiles}/sh/profile" "${setup_home}/.profile"
        mkdir -p "${setup_home}/.config/htop"
        ln -fs "${dotfiles}/sh/htoprc" "${setup_home}/.config/htop/htoprc"
        mkdir -p "${setup_home}/.config/bottom"
        ln -fs "${dotfiles}/design-system/generated/bottom.toml" "${setup_home}/.config/bottom/bottom.toml"
        mkdir -p "${setup_home}/.config/btop/themes"
        ln -fs "${dotfiles}/btop/btop.conf" "${setup_home}/.config/btop/btop.conf"
        ln -fs "${dotfiles}/design-system/generated/btop.theme" "${setup_home}/.config/btop/themes/dotfiles.theme"
        mkdir -p "${setup_home}/.local/share/z"
        touch "${setup_home}/.z"
        ln -fs "${dotfiles}/share/z.sh" "${setup_home}/.local/share/z/z.sh"
        # Retire only the symlink previously owned by this repository.
        if [[ -L "$setup_home/.config/starship.toml" && "$(readlink "$setup_home/.config/starship.toml")" == "$dotfiles/sh/starship.toml" ]]; then
            rm -- "$setup_home/.config/starship.toml"
        fi
        mkdir -p "${setup_home}/.config/atuin"
        ln -fs "${dotfiles}/sh/atuin.toml" "${setup_home}/.config/atuin/config.toml"
        mkdir -p "${setup_home}/.config/atuin/themes"
        ln -fs "${dotfiles}/design-system/generated/atuin.toml" "${setup_home}/.config/atuin/themes/dotfiles.toml"
        ln -fs "${dotfiles}/sh/dircolors" "${setup_home}/.dir_colors"
        mkdir -p "${setup_home}/.config/eza"
        ln -fs "${dotfiles}/design-system/generated/eza.yml" "${setup_home}/.config/eza/theme.yml"
        ln -fs "${dotfiles}/bash/bashrc" "${setup_home}/.bashrc"
        ln -fs "${dotfiles}/bash/bashenv" "${setup_home}/.bashenv"
        ln -fs "${dotfiles}/bash/bashrc" "${setup_home}/.bashrc"
        ln -fs "${dotfiles}/bash/bashprofile" "${setup_home}/.bash_profile"
        ln -fs "${setup_home}/.alias" "${setup_home}/.bashalias"
        mkdir -p "${setup_home}/.config/glow"
        ln -fs "${dotfiles}/sh/glow.yml" "${setup_home}/.config/glow/glow.yml"
        ln -fs "${dotfiles}/design-system/generated/glow.json" "${setup_home}/.config/glow/theme.json"
        ;;
    zsh-config)
        ln -fs "${dotfiles}/zsh/zshrc" "${setup_home}/.zshrc"
        ln -fs "${dotfiles}/zsh/zlogout" "${setup_home}/.zlogout"
        ln -fs "${dotfiles}/zsh/zlogin" "${setup_home}/.zlogin"
        ln -fs "${dotfiles}/zsh/zshenv" "${setup_home}/.zshenv"
        mkdir -p "${setup_home}/.config/zsh/"
        mkdir -p "${setup_home}/.local/share/zsh/"
        mkdir -p "${setup_home}/.local/share/zsh/site-functions"
        mkdir -p "${setup_home}/.zsh/completions"
        mkdir -p "${setup_home}/.zsh/cache"
        ln -fs "${dotfiles}/zsh/zshenv" "${setup_home}/.zshenv"
        ln -fns "${dotfiles}/zsh/zsh-autosuggestions" "${setup_home}/.local/share/zsh/autosuggestions"
        ln -fns "${dotfiles}/zsh/zsh-syntax-highlighting" "${setup_home}/.local/share/zsh/zsh-syntax-highlighting"
        ln -fns "${dotfiles}/zsh/zsh-github-copilot.plugin.zsh" "${setup_home}/.local/share/zsh/zsh-github-copilot.zsh"
        ln -fs "${dotfiles}/zsh/tmux-auto-title.zsh" "${setup_home}/.local/share/zsh/tmux-auto-title.zsh"
        ln -fs "${dotfiles}/zsh/zellij-auto-title.zsh" "${setup_home}/.local/share/zsh/zellij-auto-title.zsh"
        ln -fs "${dotfiles}/zsh/zellij-navigation.zsh" "${setup_home}/.local/share/zsh/zellij-navigation.zsh"
        bash "$make_scripts/completions.sh" "$setup_home"
        ;;
    zsh-plugins)
        check_command "git"
        [ -e "${setup_home}/.local/share/fzf-tab/.git" ] ||
        git clone -q https://github.com/Aloxaf/fzf-tab "${setup_home}/.local/share/fzf-tab"
        ;;
    tmux-config)
        mkdir -p "${setup_home}/.config/tmux/"
        ln -fs "${dotfiles}/rc/tmux.conf" "${setup_home}/.config/tmux"
        ln -fs "${dotfiles}/rc/tmux.conf" "${setup_home}/.tmux.conf"
        ;;
    zellij-status)
        status_wasm=${6:-$dotfiles/zellij/status/target/wasm32-wasip1/release/lane-status.wasm}
        if [ "$status_wasm" = "$dotfiles/zellij/status/target/wasm32-wasip1/release/lane-status.wasm" ]; then
            python3 "$dotfiles/scripts/zellij-artifacts.py" plugin lane-status \
                "$dotfiles/zellij/status" "$dotfiles/zellij/status/target" "$status_wasm"
        else
            test -s "$status_wasm"
        fi
        ;;
    zellij-config)
        python3 "$make_scripts/zellij-config.py" "$setup_home"
        status_wasm=${6:-$dotfiles/zellij/status/target/wasm32-wasip1/release/lane-status.wasm}
        status_available=false
        if [ -s "$status_wasm" ]; then
            status_available=true
            if command -v zellij >/dev/null 2>&1; then
                case "$(zellij --version 2>/dev/null || true)" in
                    'zellij 0.46.'*) ;;
                    *) status_available=false ;;
                esac
            fi
        fi
        mkdir -p "$setup_home/.config/zellij/layouts" "$setup_home/.config/zellij/plugins" "$setup_home/.config/zellij/themes" "$setup_home/.local/bin" "$setup_home/.local/share/zsh"
        ln -fs "$dotfiles/design-system/generated/zellij.kdl" "$setup_home/.config/zellij/themes/dotfiles.kdl"
        ln -fs "$dotfiles/zellij/file-routes.toml" "$setup_home/.config/zellij/file-routes.toml"
        if [ "$status_available" = true ]; then
            ln -fs "$status_wasm" "$setup_home/.config/zellij/plugins/lane-status.wasm"
            ln -fs "$dotfiles/zellij/config.kdl" "$setup_home/.config/zellij/config.kdl"
        else
            ln -fs "$dotfiles/zellij/config-legacy.kdl" "$setup_home/.config/zellij/config.kdl"
        fi
        ln -fs "$dotfiles/zsh/zellij-auto-title.zsh" "$setup_home/.local/share/zsh/zellij-auto-title.zsh"
        ln -fs "$dotfiles/zsh/zellij-navigation.zsh" "$setup_home/.local/share/zsh/zellij-navigation.zsh"
        for source in "$dotfiles"/zellij/layouts/*.kdl; do
            [ -f "$source" ] || continue
            ln -fs "$source" "$setup_home/.config/zellij/layouts/"
        done
        if [ "$status_available" != true ]; then
            ln -fs "$dotfiles/zellij/layouts/tmux-native.kdl" "$setup_home/.config/zellij/layouts/tmux.kdl"
        fi
        for source in "$dotfiles"/bin/zellij-*; do
            if [ -L "$source" ] || { [ -f "$source" ] && [ -x "$source" ]; }; then
                ln -fs "$source" "$setup_home/.local/bin/"
            fi
        done
        ;;
    sql-formatters)
        mkdir -p "${setup_home}/.local/bin"
        ln -fs "${dotfiles}/rc/sql-formatter.json" "${setup_home}/.sql-formatter.json"
        ln -fs "${dotfiles}/rc/sqlfluff" "${setup_home}/.sqlfluff"
        ln -fs "${dotfiles}/bin/sql-format-bigquery" "${setup_home}/.local/bin/sql-format-bigquery"
        check_command "${uv}"
        "${uv}" run --script "${dotfiles}/bin/sql-format-bigquery" --help >/dev/null
        ;;
    vim-config)
        touch "${setup_home}/.netrc"
        mkdir -p "${setup_home}/.cache/nvim/undo"
        mkdir -p "${setup_home}/.config/"
        ln -fns "${dotfiles}/vim" "${setup_home}/.vim"
        ln -fs "${dotfiles}/vim/init.vim" "${setup_home}/.vimrc"
        ln -fns "${dotfiles}/nvim" "${setup_home}/.config/nvim"
        ln -fs "${dotfiles}/.lua-format" "${setup_home}/.lua-format"
        mkdir -p "${setup_home}/.local/share/nvim/site/autoload"
        mkdir -p "${setup_home}/.local/share/nvim/min"
        ln -fns "${dotfiles}/ctags" "${setup_home}/.ctags.d"
        ;;
    nvim-gh-review)
        mkdir -p "${setup_home}/.local/bin"
        ln -fs "${dotfiles}/bin/nvim-gh-review" "${setup_home}/.local/bin/nvim-gh-review"
        ;;
    X)
        check_os "Linux"
        ln -fs "${dotfiles}/rc/Xresources" "${setup_home}/.Xresources"
        ln -fs "${dotfiles}/rc/Xresources" "${setup_home}/.Xdefaults"
        ln -fs "${dotfiles}/rc/xinitrc" "${setup_home}/.xinitrc"
        ln -fs "${dotfiles}/rc/xsessionrc" "${setup_home}/.xsessionrc"
        ln -fs "${dotfiles}/rc/xscreensaver" "${setup_home}/.xscreensaver"
        ;;
    ruby)
        ln -fs "${dotfiles}/ruby/irbrc" "${setup_home}/.irbrc"
        ln -fs "${dotfiles}/ruby/pryrc" "${setup_home}/.pryrc"
        ln -fs "${dotfiles}/ruby/rdebugrc" "${setup_home}/.rdebugrc"
        ln -fs "${dotfiles}/ruby/gemrc" "${setup_home}/.gemrc"
        ln -fs "${dotfiles}/ruby/rspec" "${setup_home}/.rspec"
        ;;
    mergiraf-config)
        check_command "mergiraf"
        attributes_dir="$setup_home/.config/dotfiles/mergiraf"
        mkdir -p "$attributes_dir"
        attributes_stage=$(mktemp "$attributes_dir/attributes.XXXXXX")
        trap 'rm -f "$attributes_stage"' EXIT
        cat "$dotfiles/git/gitattributes" > "$attributes_stage"
        printf '\n' >> "$attributes_stage"
        mergiraf languages --gitattributes >> "$attributes_stage"
        mv "$attributes_stage" "$attributes_dir/attributes"
        ln -fs "$attributes_dir/attributes" "$setup_home/.gitattributes"
        ;;
    git)
        if [[ -n ${DOTFILES_STAGEHAND_ENABLED:-} ]]; then
            case "$DOTFILES_STAGEHAND_ENABLED" in true|false) ;; *) exit 1 ;; esac
            if [[ $DOTFILES_STAGEHAND_ENABLED == true ]]; then
                config_root="${XDG_CONFIG_HOME:-$setup_home/.config}"
                stagehand_config="$config_root/stagehand/config.json"
                legacy_config="$config_root/worktree-manager/config.json"
                if [[ ! -e $stagehand_config && ! -L $stagehand_config && ! -e $legacy_config && ! -L $legacy_config ]]; then
                    mkdir -p "${stagehand_config%/*}"
                    (set -o noclobber; cat "$dotfiles/stagehand/config.json" > "$stagehand_config")
                fi
            fi
            hook_config="$setup_home/.config/dotfiles/stagehand.gitconfig"
            mkdir -p "${hook_config%/*}"
            for event in pre post checkout; do
                git config --file "$hook_config" "hook.stagehand-$event.enabled" "$DOTFILES_STAGEHAND_ENABLED"
                git config --file "$hook_config" "hook.worktree-policy-$event.enabled" false
            done
        fi
        mkdir -p "${setup_home}/.local/libexec"
        ln -fs "${dotfiles}/scripts/stagehand-git-hook" "${setup_home}/.local/libexec/stagehand-git-hook"
        if [[ -n ${DOTFILES_STAGEHAND_ENABLED:-} ]]; then
            for old_hook in git-worktree-policy git-worktree-policy-hook worktree-cleanup; do
                old_path="${setup_home}/.local/bin/$old_hook"
                if [[ -L $old_path && $(readlink "$old_path") == "${dotfiles}/bin/$old_hook" ]]; then
                    rm -f "$old_path"
                fi
            done
        fi
        ln -fs "${dotfiles}/git/gitconfig" "${setup_home}/.gitconfig"
        ln -fs "${dotfiles}/git/gitignore" "${setup_home}/.gitignore"
        ln -fs "${dotfiles}/git/gitcommit" "${setup_home}/.gitcommit"
        ln -fs "${dotfiles}/git/gitattributes" "${setup_home}/.gitattributes"
        common_gitdir=$(git -C "$dotfiles" rev-parse --path-format=absolute --git-common-dir)
        hooks_dir="$common_gitdir/hooks"
        ln -fs "${dotfiles}/git/hooks/pre-commit" "$hooks_dir/pre-commit"
        ln -fs "${dotfiles}/git/hooks/commit-msg" "$hooks_dir/commit-msg"
        ;;
    gpg)
        mkdir -p "${setup_home}/.gnupg"
        ln -fs "${dotfiles}/rc/gpg.conf" "${setup_home}/.gnupg/gpg.conf"
        ln -fs "${dotfiles}/rc/gpg-agent.conf" "${setup_home}/.gnupg/gpg-agent.conf"
        chmod 700 "${setup_home}/.gnupg"
        ;;
    yabai)
        check_os "Darwin"
        mkdir -p "${setup_home}/.config/skhd"
        ln -fs "${dotfiles}/yabai/skhdrc" "${setup_home}/.config/skhd/skhdrc"
        mkdir -p "${setup_home}/.config/yabai"
        ln -fs "${dotfiles}/yabai/yabairc" "${setup_home}/.config/yabai/yabairc"
        mkdir -p "${setup_home}/.config/borders"
        ln -fs "${dotfiles}/yabai/bordersrc" "${setup_home}/.config/borders/bordersrc"
        ;;
    polybar)
        check_os "Linux"
        mkdir -p "${setup_home}/.config"
        ln -fns "${dotfiles}/polybar" "${setup_home}/.config/polybar"
        ;;
    bspwm)
        check_os "Linux"
        link_theme
        mkdir -p "${setup_home}/.config/bspwm"
        mkdir -p "${setup_home}/.config/sxhkd"
        mkdir -p "${setup_home}/.config/rofi"
        touch "${setup_home}/.xsession"
        ln -fs "${dotfiles}/bspwm/bspwmrc" "${setup_home}/.config/bspwm/bspwmrc"
        ln -fs "${dotfiles}/bspwm/sxhkdrc" "${setup_home}/.config/sxhkd/sxhkdrc"
        ln -fs "${dotfiles}/rc/config.rasi" "${setup_home}/.config/rofi/config.rasi"
        ;;
    kitty-config)
        mkdir -p "${setup_home}/.config/kitty"
        ln -fs "${dotfiles}/kitty/kittyconf" "${setup_home}/.config/kitty/kitty.conf"
        ln -fs "${dotfiles}/kitty/close_tab_with_confirmation.py" "${setup_home}/.config/kitty/close_tab_with_confirmation.py"
        ln -fs "${dotfiles}/kitty/open_last_url.py" "${setup_home}/.config/kitty/open_last_url.py"
        ln -fs "${dotfiles}/kitty/launch_hints.py" "${setup_home}/.config/kitty/launch_hints.py"
        for retired in select_hint.py hint_overlay.py hint_renderer.py hint_session.py; do
            link="${setup_home}/.config/kitty/$retired"
            if [[ -L "$link" && "$(readlink "$link")" == "${dotfiles}/kitty/$retired" ]]; then
                rm -- "$link"
            fi
        done
        ln -fs "${dotfiles}/kitty/tab_bar.py" "${setup_home}/.config/kitty/tab_bar.py"
        ;;
    python)
        mkdir -p "${setup_home}/.config/"
        ln -fs "${dotfiles}/python/pycodestyle" "${setup_home}/.config/pycodestyle"
        ;;
    wezterm)
        mkdir -p "${setup_home}/.config/wezterm"
        ln -fs "${dotfiles}/wezterm.lua" "${setup_home}/.wezterm.lua"
        ln -fs "${dotfiles}/wezterm.lua" "${setup_home}/.config/wezterm/wezterm.lua"
        ;;
    go)
        mkdir -p "${setup_home}/.config/go"
        ln -fs "${dotfiles}/go/env" "${setup_home}/.config/go/env"
        ;;
    cargo)
        mkdir -p "${setup_home}/.cargo"
        ln -fs "${dotfiles}/cargo/config.toml" "${setup_home}/.cargo/config.toml"
        ;;
    dev-cache-config)
        mkdir -p "${setup_home}/.local/bin" "${setup_home}/.config"
        ln -fs "${dotfiles}/bin/dev-cache-prune" "${setup_home}/.local/bin/dev-cache-prune"
        test -f "${setup_home}/.config/dev-cache-budgets.json" || cp "${dotfiles}/rc/dev-cache-budgets.json" "${setup_home}/.config/dev-cache-budgets.json"
        ;;
    claude-config)
        claude_dir="${CLAUDE_CONFIG_DIR:-"$setup_home/.claude"}"
        theme_file="$dotfiles/design-system/generated/sage-midnight.json"
        mkdir -p "$setup_home/.claude/themes" "$setup_home/.claude/local"
        ln -fs "$theme_file" "$setup_home/.claude/themes/sage-midnight.json"
        ln -fs "${dotfiles}/.claude/settings.json" "${setup_home}/.claude/settings.json"
        if [[ ! "$claude_dir" -ef "$setup_home/.claude" ]]; then
            mkdir -p "$claude_dir/themes"
            ln -fs "$theme_file" "$claude_dir/themes/sage-midnight.json"
            python3 "$make_scripts/claude-theme.py" "$dotfiles/.claude/settings.json" "$claude_dir/settings.json"
        fi
        ln -fs "${dotfiles}/claude/CLAUDE.md" "${setup_home}/.claude/CLAUDE.md"
        ln -fs "${dotfiles}/claude/CONSTITUTION.md" "${setup_home}/.claude/CONSTITUTION.md"
        for d in commands workflows; do
            if [ -L "${setup_home}/.claude/$d" ]; then
                rm "${setup_home}/.claude/$d"
            fi
            mkdir -p "${setup_home}/.claude/$d"
            for link in "${setup_home}/.claude/$d/"*; do
                if [ -L "$link" ] && [ ! -e "$link" ]; then
                    case "$(readlink "$link")" in
                        "${dotfiles}/claude/$d/"*) rm "$link" ;;
                    esac
                fi
            done
            for f in "${dotfiles}/claude/$d/"*; do
                [ -e "$f" ] || continue
                ln -fs "$f" "${setup_home}/.claude/$d/"
            done
        done
        ln -fs "${dotfiles}/bin/claude-wrapper" "${setup_home}/.claude/local/claude-wrapper"
        check_command "git"
        git -C "${dotfiles}" config filter.claude-settings.clean 'jq --indent 2 "del(.feedbackSurveyState)"'
        git -C "${dotfiles}" config filter.claude-settings.smudge cat
        check_command "jq"
        ;;
    codex-env)
        theme_dir="${CODEX_HOME:-"$setup_home/.codex"}/themes"
        mkdir -p "$theme_dir"
        ln -fs "$dotfiles/design-system/generated/sage-midnight.tmTheme" "$theme_dir/sage-midnight.tmTheme"
        mkdir -p "${setup_home}/.codex"
        if [ ! -e "${setup_home}/.codex/.env" ] && [ ! -L "${setup_home}/.codex/.env" ] ||
            [ "$(readlink "${setup_home}/.codex/.env")" = "${dotfiles}/codex/env" ]; then
            if [ -f "${setup_home}/.config/bedrock/env" ]; then
                ln -fs "${setup_home}/.config/bedrock/env" "${setup_home}/.codex/.env"
            else
                ln -fs "${dotfiles}/codex/env" "${setup_home}/.codex/.env"
            fi
        fi
        ;;
    codex-guidance)
        if [ ! -e "${setup_home}/.codex/bedrock.config.toml" ] && [ ! -L "${setup_home}/.codex/bedrock.config.toml" ] &&
            [ -f "${dotfiles}/codex/bedrock.config.toml" ]; then
            ln -fs "${dotfiles}/codex/bedrock.config.toml" "${setup_home}/.codex/bedrock.config.toml"
        fi
        codex_easypost=${6:-false}
        set -- "${dotfiles}/codex/AGENTS.md"
        if [ "$codex_easypost" = true ]; then
            set -- "$@" "${dotfiles}/codex/AGENTS.easypost.md"
        fi
        if [ -f "${dotfiles}/codex/AGENTS.local.md" ]; then
            set -- "$@" "${dotfiles}/codex/AGENTS.local.md"
        fi
        cat "$@" > "${setup_home}/.codex/AGENTS.md"
        ;;
    quarto)
        mkdir -p "${setup_home}/.config/quarto"
        ln -fns "${dotfiles}/quarto/styles" "${setup_home}/.config/quarto/styles"
        ln -fs "${dotfiles}/quarto/_quarto.yml" "${setup_home}/.config/quarto/_quarto.yml"
        echo "✓ Quarto configuration linked"
        ;;
    presenterm)
        mkdir -p "${setup_home}/.config/presenterm"
        ln -fs "${dotfiles}/presenterm/config.toml" "${setup_home}/.config/presenterm/config.toml"
        ;;
    mail)
        echo "Setting up email configuration..."
        mkdir -p "${setup_home}/.config/neomutt"
        mkdir -p "${setup_home}/.cache/neomutt/headers"
        mkdir -p "${setup_home}/.cache/neomutt/bodies"
        mkdir -p "${setup_home}/.local/share/msmtp"
        ln -fs "${dotfiles}/mail/mbsyncrc" "${setup_home}/.mbsyncrc"
        ln -fs "${dotfiles}/mail/notmuch-config" "${setup_home}/.notmuch-config"
        ln -fs "${dotfiles}/mail/msmtprc" "${setup_home}/.msmtprc"
        ln -fs "${dotfiles}/mail/neomuttrc" "${setup_home}/.config/neomutt/neomuttrc"
        echo "✓ Email configuration files linked"
        echo ""
        echo "Next steps:"
        echo "  1. Run: bash ${dotfiles}/mail/setup-email.sh"
        echo "  2. Follow the prompts to configure your Gmail account"
        echo "  3. Launch neomutt when done"
        ;;
    ui-review)
        check_command "node"
        check_command "npm"
        python3 "${dotfiles}/scripts/install-viewrule.py"
        mkdir -p "${setup_home}/.local/bin"
        ln -fs "${dotfiles}/bin/ui-review" "${setup_home}/.local/bin/ui-review"
        ln -fs "${dotfiles}/bin/ui-review" "${setup_home}/.local/bin/viewrule"
        echo "Viewrule installed. Use /ui-review in Claude Code or viewrule --help."
        ;;
    epenv)
        destination="${setup_home}/.local/bin/epenv"
        source="${dotfiles}/bin/epenv"
        if [ -e "$destination" ] || [ -L "$destination" ]; then
            if [ ! -L "$destination" ] || [ "$(readlink "$destination")" != "$source" ]; then
                printf 'epenv: preserving existing destination: %s\n' "$destination" >&2
                exit 1
            fi
        else
            mkdir -p "${setup_home}/.local/bin"
            ln -s "$source" "$destination"
        fi
        ;;
    undercurl)
        printf '\e[4:3mUndercurled?\n'
        ;;
    *) printf 'Unknown configuration target: %s\n' "$target" >&2; exit 1 ;;
esac

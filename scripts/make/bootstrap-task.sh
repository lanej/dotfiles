#!/usr/bin/env bash
set -e

task=$1
dotfiles=$2
# NOTE: The checkout path is supplied by Make and may refer to a worktree.
# shellcheck source-path=SCRIPTDIR source=../../bootstrap.sh
source "$dotfiles/bootstrap.sh"
case "$task" in
    zellij-runtime)
        prepare_bootstrap_environment
        bootstrap_load_adapter zellij
        install_zellij_runtime
        ;;
    kitty-terminfo) bootstrap_load_adapter kitty && setup_kitty_terminfo ;;
    *) printf 'Unknown bootstrap task: %s\n' "$task" >&2; exit 1 ;;
esac

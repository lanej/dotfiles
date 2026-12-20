#!/usr/bin/env bash
set -euo pipefail

dotfiles=$1
for file in "$dotfiles"/sh/alias "$dotfiles"/sh/functions "$dotfiles"/sh/profile "$dotfiles"/sh/interactive/*.sh; do
	bash -n -- "$file"
	zsh -f -n -- "$file"
done

for file in "$dotfiles"/bash/* "$dotfiles"/bootstrap/lib/*.sh "$dotfiles"/bootstrap/installers/*.sh; do
	bash -n -- "$file"
done

#!/bin/bash

alias g="git"
alias gpr="hub pull-request"
alias gpro='hub pull-request -o'

# The hidden first field holds the exact action key; fzf displays the comparison text.
_dotfiles_git_select() {
	local kind=$1 prompt=$2 visible='2..' preview_key='{1}'
	if [ "$kind" = pr ]; then
		visible=2
		preview_key='{3}'
	fi
	# shellcheck disable=SC2016
	dotfiles-fzf --fit-preview=detail --reverse +m --delimiter='\t' --with-nth="$visible" --tiebreak=index \
		--prompt="$prompt" --bind alt-j:preview-down,alt-k:preview-up \
		--preview-window="$(fzf_preview_window)" \
		--preview '"$HOME/.files/bin/dotfiles-preview" git '"$kind $preview_key"
}

prco() {
	local candidates selected number client=hub
	command -v hub >/dev/null 2>&1 || client=gh
	if ! command -v "$client" >/dev/null 2>&1; then
		printf '%s\n' 'Pull request checkout requires hub or gh.' >&2
		return 127
	fi
	candidates=$(python3 "$HOME/.files/scripts/git-picker.py" pr-list "$client") || return
	if [ -z "$candidates" ]; then
		printf '%s\n' 'No open pull requests.' >&2
		return 0
	fi
	selected=$(printf '%s\n' "$candidates" | _dotfiles_git_select pr 'Check out PR > ') || return
	[ -n "$selected" ] || return 0
	number=${selected%%$'\t'*}
	case "$number" in ''|*[!0-9]*) return 1 ;; esac
	"$client" pr checkout "$number"
}

alias wip="git add -A >/dev/null && git commit -m \"wip\" >/dev/null && echo \"it good\""

current_version() {
	git tag -l 'v*' | sed -E 's/^v//g' | sort -g | tail -n 1
}

current_semver() {
	git tag -l | grep -E '[0-9]+\.[0-9]+\.[0-9]+' | sort -g | tail -n 1
}

git_checkout_branch() {
	local selected
	selected=$(git for-each-ref --sort=-committerdate \
		--format='%(refname:lstrip=2)%09%(HEAD) %(refname:lstrip=2)  %(contents:subject)' refs/heads/ |
		awk -F '\t' '$1 !~ /phabricator/' |
		_dotfiles_git_select branch 'Switch branch > ') || return
	[ -z "$selected" ] || git switch -- "${selected%%$'\t'*}"
}

git_track_branch() {
	local selected
	selected=$(git for-each-ref --no-merged=HEAD --sort=-committerdate \
		--format='%(symref)%09%(refname)%09%(refname:lstrip=2)  %(contents:subject)' refs/remotes/ |
		awk '/^\t/ { sub(/^\t/, ""); print }' |
		_dotfiles_git_select remote 'Track branch > ') || return
	[ -z "$selected" ] || git switch --track -- "${selected%%$'\t'*}"
}

git_search_log() {
	local selected
	selected=$(git log --no-color --no-show-signature --format='%H%x09%h  %s%d' --decorate=short \
		--decorate-refs-exclude="tags/$(basename "$PWD")*" --decorate-refs-exclude='refs/tags/phabricator/*' |
		_dotfiles_git_select commit 'Show commit > ') || return
	[ -z "$selected" ] || git show "${selected%%$'\t'*}" --
}

alias max-delta=delta --max-line-length=0

git_authors() {
	git authors -e | rg '\s*(\d+)\s+.*<(.*)>' -r '$1,$2' | awk -F, '{ Authors[$2]+=$1 } END { for (author in Authors) { print author","Authors[author] } }' | sort -t, -nk2 | termgraph --color=blue
}

grm() {
	git status | grep deleted | awk '{print $3}' | xargs git rm
}

gh-clone() {
	python3 "$HOME/.files/scripts/clone-picker.py" pick github "$(fzf_preview_window metadata)" -- "${1:-}"
}

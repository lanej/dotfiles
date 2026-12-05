#!/bin/bash

alias g="git"
alias gpr="hub pull-request"
alias gpro='hub pull-request -o'

alias prco='hub pr list | dotfiles-fzf | egrep -o "\d+" | xargs hub pr checkout'

alias wip="git add -A >/dev/null && git commit -m \"wip\" >/dev/null && echo \"it good\""

current_version() {
	git tag -l 'v*' | sed -E 's/^v//g' | sort -g | tail -n 1
}

current_semver() {
	git tag -l | grep -E '[0-9]+\.[0-9]+\.[0-9]+' | sort -g | tail -n 1
}

git_checkout_branch() {
	target=$(git for-each-ref --format='%(refname:short)' --sort=-committerdate refs/heads/ | grep -v 'phabricator' | dotfiles-fzf --reverse --bind alt-j:preview-down,alt-k:preview-up --preview "git diff --stat --summary --color -p $(git symbolic-ref refs/remotes/origin/HEAD --short | xargs git merge-base --fork-point)...{} | delta" --preview-window="$(fzf_preview_window)") || return
	git switch "$target"
}

git_search_log() {
	git log --oneline --color=always --decorate --decorate-refs-exclude="tags/$(basename "$PWD")*" --decorate-refs-exclude="refs/tags/phabricator/*" --exclude="refs/tags/phabricator/*" | dotfiles-fzf --ansi --reverse +m --tiebreak=index --bind alt-j:preview-down,alt-k:preview-up --preview "git show {+1} --color=always | delta" | awk "{ print \$1 }" | xargs --no-run-if-empty git show
}

alias max-delta=delta --max-line-length=0

git_authors() {
	git authors -e | rg '\s*(\d+)\s+.*<(.*)>' -r '$1,$2' | awk -F, '{ Authors[$2]+=$1 } END { for (author in Authors) { print author","Authors[author] } }' | sort -t, -nk2 | termgraph --color=blue
}

grm() {
	git status | grep deleted | awk '{print $3}' | xargs git rm
}

gh-clone() {
	local selected
	local initial_query="${1:-}"

	# Helper function for searching
	_do_search() {
		local query="$1"
		if [ -z "$query" ]; then
			echo "Type a query and press CTRL-R to search"
			return
		fi
		gh search repos "$query" --limit 100 --json fullName 2>/dev/null | jq -rc ".[] | .fullName"
	}

	# Initial search if query provided
	local initial_results
	if [ -n "$initial_query" ]; then
		initial_results=$(_do_search "$initial_query")
	else
		initial_results="Type a query and press CTRL-R to search"
	fi

	selected=$(echo "$initial_results" | \
		dotfiles-fzf --ansi \
		--reverse \
		--multi \
		--prompt="GitHub repo> " \
		--header=$'CTRL-R: Search | WilDcards: * | Qualifiers: repo: user: org: language: topic: in:name,description,readme\n─────────────────────────────────────────────────────────────────────────────' \
		--bind='ctrl-r:change-prompt(Searching {q}...> )+reload([ -n {q} ] && gh search repos {q} --limit 100 --json fullName 2>/dev/null | jq -rc ".[] | .fullName" || echo "Type a query and press CTRL-R to search")+clear-query+change-prompt(GitHub repo> )' \
		--preview='gh repo view {} 2>/dev/null | COLORTERM=truecolor CLICOLOR_FORCE=1 glow --style "${DOTFILES_THEME_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/theme}/glow.json" || echo "Loading preview..."' \
		--preview-window="$(fzf_preview_window)")

	if [ -n "$selected" ]; then
		echo "$selected" | while read -r line; do
			if [[ "$line" == *"/"* ]] && [[ "$line" != *"Type a query"* ]]; then
				echo "📥 Cloning $line..."
				gh repo clone "$line" ~/src/"$(basename "$line")"
			fi
		done
	fi
}

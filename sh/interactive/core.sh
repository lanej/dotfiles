#!/bin/bash

alias c="clear"
alias copy="tr -d '\n' | pbcopy"
alias cpr='copy -r'
alias curl-ttfb='curls -o /dev/null -w "Connect: %{time_connect} TTFB: %{time_starttransfer} Total time: %{time_total} \n"'
alias curls='curl -s'
alias fucking='sudo'
alias frec='python3 "$HOME/.files/scripts/file-history.py" pick --global'

alias mytop="vtop -t monokai"
alias nerd='vim +NERDTree'
alias please='sudo'

alias pt=papertrail

alias reshell="exec -l \$SHELL"
alias restart='sudo reboot'

alias rmr='rm -r'

alias root='sudo su -'
alias shutdown='sudo halt'
alias sp='source ~/.bash_profile'
alias tfl='tail -Fn30 log/*.log'
alias to_html="w3m -dump -T text/html"
alias todo="todoist add"
alias untar='tar xvfz'
alias v='nvim'

if ! command -v tmx >/dev/null 2>&1; then
	alias tmx="tmux attach || tmux new"
fi

if ! command -v zj >/dev/null 2>&1; then
	alias zj='zellij-attach'
fi

fixssh() {
	if [ -r "$HOME/.local/bin/fix-ssh" ]; then
		# shellcheck disable=SC1091
		. "$HOME/.local/bin/fix-ssh" || return
	fi
	ssh-add -l
}

myip() {
	dig +short myip.opendns.com @resolver1.opendns.com
}

alias tn="tmux new"

alias rand="od -vAn -N2 -tu2 < /dev/urandom"

homer-fade() {
	python3 -c "import plotext as plt; path = 'homer.gif'; plt.download(plt.test_gif_url, path); plt.play_gif(path); plt.show(); plt.delete_file(path)"
}

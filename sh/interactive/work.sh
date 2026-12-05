#!/bin/bash

alias arc-revision="git log origin/master..HEAD | grep 'Differential Revision' | grep -o \"https://phab\\..*\" | head -n1 | xargs basename 2>/dev/null"
alias arc-update="arc-revision | xargs arc diff --update"

lsearch() {
	lancer search "$1" | glow -p
}

phab_diffs() {
	echo "{\"attachments\":{\"projects\":true},\"constraints\": {\"authorPHIDs\": [\"$1\"]}}" | arc call-conduit -- differential.revision.search | jq -r '.response.data | sort_by(.fields.dateModified)  | .[] | "**" + (.fields.dateModified|todate) + "** [" + .fields.title  + "](" + .fields.uri + ") -> " + .fields.status.name + "\n" + .fields.summary' | dotfiles-view --language markdown
}

phab_diff() {
	echo "{\"objectIdentifier\":\"$1\"}" | arc call-conduit -- transaction.search | jq -sr '[ .[] | .response.data | .[] | select(.authorPHID | test("PHID-USER")) ] | reverse | group_by(.groupID) | .[] | .[] | { .comments[].content.raw, fields }' | rg -v '\[\]' | rg --passthru '\{.*\}' -r '' | dotfiles-view --language markdown
}

phab_repo_files() {
	# shellcheck disable=SC2034
	page=$(echo "{\"queryKey\":\"5K12TorDVnuo\"}" | arc call-conduit -- diffusion.repository.search | jq -c '.response.data[].fields.name')
	for repo in $(); do
		result=$(arc call-conduit -- diffusion.filecontentquery <<<"{\"path\":\"$1\",\"repository\":$repo}" 2>/dev/null | jq -ec '.response.filePHID')
		if [ -n "$result" ]; then
			echo "{\"phid\":$result}" | arc call-conduit -- file.download | jq -r '.response' | base64 -d
		fi

	done
}
request-trace() {
	elasticsearch-simplequery -s "$(date --date='14 days ago' +%Y-%m-%d)" -e today request_log "msg.request_uuid:$1" -o - | jq -r '"\(.timestamp)[\(.timestamp/1000|todate)],\(.msg.response.status),\(.msg.request.method),{\(.application_name)}\(.msg.request.url)"' | sort | xsv table
}

api-request-trace() {
	# FIXME: not working
	while getopts ":c:p:" o; do
		case "${o}" in
		c)
			echo "compact"
			;;
		?)
			echo "script usage: $(basename \$0) [-c]" >&2
			exit 1
			;;
		esac
	done
	shift $((OPTIND - 1))

	# query for entry
	entry=$(elasticsearch-simplequery -s "$(date --date='14 days ago' +%Y-%m-%d)" -e today easypost-requestlog "msg.request_uuid:$1" -o -)
	export entry

	# request
	jq -r '"\u001b[36m" + .msg.request.method + " " + .msg.request.url + "\u001b[0m \n" + (.msg.request.headers | to_entries | map("\u001b[34m" + .key + "\u001b[0m: " + .value) | join("\n"))' <<<"$entry"
	jq "$2" '.msg.params_full|fromjson?' <<<"$entry"

	echo ""
	# response
	jq -r '"\u001b[36m" +(.msg.response.http_status|tostring) + " [user_id:" + (.msg.user.id|tostring)  + ", network_ms:" + (.msg.network_time_ms|floor|tostring) + ", query_ms: " + (.msg.query_time_ms|floor|tostring) + ", duration_ms:" + (.msg.duration_ms|floor|tostring) + "]\u001b[0m \n" + (.msg.response.headers | to_entries | map("\u001b[34m" + .key + "\u001b[0m: " + .value) | join("\n"))' <<<"$entry"
	jq "$2" '.msg.response.body|fromjson?' <<<"$entry"
}

monitor-deploy() {
	kread tail deploy.events | jq -c "select(.msg.service == \"$1\") | { host: .hostname } + .msg | del(.service)"
}

lookup-tracker() {
	# shellcheck disable=SC2016
	curl -s -H "Accept: application/json" "http://localhost:9292/admin/v1/trackers?is_filters=tracking_code+$1" | jq -rc '[.trackers[0,2]] | sort_by(.created_at) | .[] | (.user_id|tostring) + " " + .tracking_code' | xargs bash -c 'curl -s -H "Accept: application/json" -H "X-EasyPost-User-ID: $2" "http://localhost:9292/v1/trackers/$1?user_id=$2" | jq'
}

easypost-exception-tail() {
	kread tail easypost.exception_v1 | jq '{ at: ((.timestamp/1000)|todate) } + .msg'
}

alias p=pulumi
alias k=kubectl

phab-clone() {
	local selected
	# shellcheck disable=SC2016
	selected=$(phab repository search --output jsonl 2>&1 |
		grep -v "^Error:" |
		jq -r 'select(.fields != null) | .fields.shortName' |
		dotfiles-fzf --height=100% --reverse -m \
			--preview '
				readme=$(phab file get -r {} README.md 2>/dev/null || phab file get -r {} readme.md 2>/dev/null)
				if [ -z "$readme" ]; then
					printf "%s\n" "No README found"
				elif command -v glow >/dev/null 2>&1; then
					printf "%s\n" "$readme" | COLORTERM=truecolor CLICOLOR_FORCE=1 glow --style "${DOTFILES_THEME_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/theme}/glow.json" -
				elif [ -x "$HOME/.files/bin/dotfiles-preview" ]; then
					printf "%s\n" "$readme" | "$HOME/.files/bin/dotfiles-preview" source --language markdown
				else
					printf "%s\n" "$readme"
				fi' \
			--preview-window "$(fzf_preview_window)")

	if [ -z "$selected" ]; then
		return 0
	fi

	echo "$selected" | while IFS= read -r repo; do
		local clone_uri
		clone_uri=$(phab repository uri "$repo")

		local clone_dir="${HOME}/src/${repo}"
		echo "Cloning $repo from $clone_uri to $clone_dir..."
		git clone "$clone_uri" "$clone_dir"
	done
}

reauth-gcloud() {
				gspace auth login
}

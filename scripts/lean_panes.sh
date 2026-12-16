#!/usr/bin/env bash
# One metadata snapshot. No screen, command line, tracker or session content.
set -euo pipefail

fail() {
	echo 'Check tmux, the exact ai-oc- session name and 1-8 tagged panes.' >&2
	exit 1
}

[[ $# == 1 && $1 =~ ^ai-oc-[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$ ]] || fail
# list-panes can resolve even "=name" as a prefix without the trailing colon.
format='#{session_name}|#{pane_id}|#{q:@oc_task}|#{?pane_dead,#{?pane_dead_signal,signal=#{pane_dead_signal},exit=#{pane_dead_status}},pid=#{pane_pid}}|#{q:@oc_task_id}|#{q:@oc_session}'
rows=$(tmux -N list-panes -s -t "=$1:" -F "$format" \
	-f '#{||:#{m:cli-*,#{@oc_task}},#{m:worker-*,#{@oc_task}}}' 2>/dev/null) || fail

workers=0
count=0
while IFS='|' read -r group pane role state task sid extra; do
	[[ $group == "$1" && $pane =~ ^%[0-9]+$ && -z $extra && $count -lt 8 ]] || fail
	[[ $role =~ ^(cli|worker)-[a-zA-Z0-9-]{1,64}$ ]] || fail
	[[ $state =~ ^((pid|exit)=[0-9]+|signal=[a-zA-Z0-9+-]+)$ ]] || fail
	[[ -z $task || $task =~ ^task_[a-zA-Z0-9_-]{1,80}$ ]] || fail
	if [[ $role == worker-* ]]; then
		[[ $sid =~ ^ses_[a-zA-Z0-9_-]{1,80}$ ]] || fail
		workers=1
		state=view-$state
	else
		[[ -z $sid ]] || fail
	fi
	lines[count]="$pane $role $state${task:+ $task}${sid:+ $sid}"
	sessions[count]=$sid
	count=$((count + 1))
done <<<"$rows"

# A TUI can outlive a turn, and a worker can outlive its TUI.
status=0
if ((workers)); then
	timer=$(command -v timeout) || timer="gtimeout"
	active=$("$timer" 10s opencode api get /api/session/active 2>/dev/null |
		jq -er '.data | select(type == "object" and
			all(to_entries[]; (.key | test("^ses_[a-zA-Z0-9_-]+$")) and .value.type == "running"))
			| keys | join(" ")' 2>/dev/null) || status=1
fi
echo "$1"
for i in "${!lines[@]}"; do
	sid=${sessions[i]}
	if [[ -n $sid ]]; then
		activity=not-active
		if ((status)); then
			activity=unknown
		elif [[ " $active " == *" $sid "* ]]; then
			activity=running
		fi
		lines[i]+=" $activity"
	fi
	echo "${lines[i]}"
done
exit "$status"

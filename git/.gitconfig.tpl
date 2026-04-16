[user]
	name = ${GIT_USER_NAME}
	email = ${GIT_USER_EMAIL}
[push]
	postBuffer = 524288000
	compression = 0
[core]
	excludesFile = ${HOME}/.gitignore_global
[diff]
	tool = sourcetree
[merge]
	tool = sourcetree
[mergetool "sourcetree"]
	cmd = /Applications/Sourcetree.app/Contents/Resources/opendiff-w.sh "$LOCAL" "$REMOTE" -ancestor "$BASE" -merge "$MERGED"
	trustExitCode = true
[difftool "sourcetree"]
	cmd = opendiff "$LOCAL" "$REMOTE"
	path =
[commit]
	template = ${HOME}/.stCommitMsg

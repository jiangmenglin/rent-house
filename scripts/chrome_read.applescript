on run argv
	set jsCode to item 1 of argv
	tell application "Google Chrome"
		return execute front window's active tab javascript jsCode
	end tell
end run

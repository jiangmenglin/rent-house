on run argv
	set p to item 1 of argv
	set jsCode to read POSIX file p as «class utf8»
	tell application "Google Chrome"
		return execute front window's active tab javascript jsCode
	end tell
end run

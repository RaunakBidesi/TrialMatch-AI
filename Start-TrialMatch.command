#!/bin/bash
cd "$(dirname "$0")" || exit 1
bash start.sh
result=$?
if [ "$result" -ne 0 ]; then printf '\nStartup failed. Read the message above. Press Return to close.\n'; read -r answer; fi
exit "$result"

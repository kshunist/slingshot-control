#!/bin/bash
# Slingshot Lab v3 - start a session (double-click, or: bash start_v3.command)
# Finds a Python with tkinter and opens slingshot_lab_v3.py. Everything else
# (4-finger gesture check, student id, session, order, layer-2 opening) is on its Home
# screen. Logs in logs/v3/. Plan: v3-plan.md
# v1 = start.command, v2 (frozen for 11/30) = start_v2.command.
cd "$(dirname "$0")" || exit 1

pause() { echo; read -r -n 1 -s -p "Press any key to close"; echo; }

# 1. Python with tkinter (python.org installer, Homebrew, then the system one)
PY=""
for c in python3.14 python3.13 python3.12 \
         /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
         /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "import tkinter" >/dev/null 2>&1; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "No Python with tkinter found. Install Python from python.org (see README.md)."
  pause; exit 1
fi
echo "Python: $("$PY" -c 'import sys, tkinter; print(sys.version.split()[0], "/ Tk", tkinter.TkVersion)')  ($PY)"

# 2. The app: participant id, session kind, order, layer 2 and practice are set
#    on its Home screen; "Next participant" starts over without quitting.
echo "Starting Slingshot Lab v3..."
"$PY" slingshot_lab_v3.py "$@"
echo "Slingshot Lab v3 closed. Logs: $(pwd)/logs/v3"
pause

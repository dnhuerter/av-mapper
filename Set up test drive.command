#!/bin/zsh
# Double-click: brings avmapper up to date, checks the setup, runs every project on the test drive
# and opens a short report (green / yellow / red per feature). The drive is only read.
cd "$(dirname "$0")" || exit 1
git pull --ff-only -q || echo "Note: could not update the code, running this version"
P=~/Library/LaunchAgents/com.avmapper.checkrecordings.plist
PY=python3
[ -x .venv/bin/python3 ] && PY=.venv/bin/python3
if [ -f "$P" ]; then  # same Python and settings as the daily run; the mail app password lives only there
  job_python=$(/usr/libexec/PlistBuddy -c "Print :ProgramArguments:0" "$P")
  [ -x "$job_python" ] && PY="$job_python"
  for k in $(/usr/libexec/PlistBuddy -c "Print :EnvironmentVariables" "$P" 2>/dev/null | awk '/ = /{print $1}'); do
    export $k="$(/usr/libexec/PlistBuddy -c "Print :EnvironmentVariables:$k" "$P")"
  done
fi
PY="${AVMAPPER_PYTHON:-$PY}"
for d in ~/.local/ffmpeg/bin ~/.local/ffmpeg /opt/homebrew/bin; do [ -x "$d/ffmpeg" ] && export PATH="$d:$PATH"; done
"$PY" -c "import aaf2" 2>/dev/null || "$PY" -m pip install -q pyaaf2
"$PY" testrun.py "$@" || exit $?
echo "Done. The report is open (Desktop/avmapper test run/Report.txt); you can close this window."

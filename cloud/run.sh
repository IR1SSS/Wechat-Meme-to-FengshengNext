#!/bin/bash
set -eu
export DISPLAY
vnc_pid=''
web_pid=''
cleanup() {
  if [ -n "$web_pid" ]; then kill "$web_pid" 2>/dev/null || true; fi
  if [ -n "$vnc_pid" ]; then kill "$vnc_pid" 2>/dev/null || true; fi
}
trap cleanup EXIT
openbox --sm-disable >/dev/null 2>&1 &
x11vnc -display "$DISPLAY" -auth "$XAUTHORITY" -rfbauth "$HOME/.vnc/passwd" -listen 127.0.0.1 -localhost -no6 -rfbport 5900 -forever -noxdamage -quiet &
vnc_pid=$!
websockify --web /usr/share/novnc 127.0.0.1:6080 127.0.0.1:5900 &
web_pid=$!
sleep 2
kill -0 "$vnc_pid" "$web_pid"
args=(--user-data-dir="$HOME/profile" --no-first-run --no-default-browser-check
  --disable-sync --disable-gpu --disable-dev-shm-usage --disable-background-timer-throttling
  --disable-renderer-backgrounding --disable-backgrounding-occluded-windows
  --lang=zh-CN --start-maximized --load-extension=/opt/wechat-cloud/extension)
if [ -f "$HOME/profile/Default/Preferences" ]; then
  args+=(--restore-last-session)
else
  args+=(https://mp.weixin.qq.com/)
fi
/opt/wechat-cloud/chrome-linux64/chrome "${args[@]}" >/dev/null 2>&1 &
browser_pid=$!
wait -n "$browser_pid" "$vnc_pid" "$web_pid"

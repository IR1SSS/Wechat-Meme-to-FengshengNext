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
flag=/run/wechat-login/restart
host=org.wechatnext.login.json
manifest=/etc/opt/chrome_for_testing/native-messaging-hosts/$host
if [ -r "$manifest" ]; then
  # Install under the actual --user-data-dir as the unprivileged browser user.
  mkdir -p "$HOME/profile/NativeMessagingHosts"
  install -m 600 "$manifest" "$HOME/profile/NativeMessagingHosts/$host"
fi
target=https://mp.weixin.qq.com/
if [ -f "$HOME/profile/Default/Preferences" ] && [ ! -f "$flag" ]; then
  target=--restore-last-session
fi
while true; do
  if [ -f "$flag" ]; then unlink "$flag"; fi
  /opt/wechat-cloud/chrome-linux64/chrome "${args[@]}" "$target" >/dev/null 2>&1 &
  browser_pid=$!
  while kill -0 "$browser_pid" 2>/dev/null && kill -0 "$vnc_pid" 2>/dev/null && kill -0 "$web_pid" 2>/dev/null; do
    if [ -f "$flag" ]; then
      kill -TERM "$browser_pid" || true
      for ((i=0; i<15; i++)); do
        if ! kill -0 "$browser_pid" 2>/dev/null; then break; fi
        sleep 1
      done
      if kill -0 "$browser_pid" 2>/dev/null; then kill -KILL "$browser_pid" || true; fi
      wait "$browser_pid" || true
      target=https://mp.weixin.qq.com/
      break
    fi
    sleep 2
  done
  if [ ! -f "$flag" ]; then exit 1; fi
done

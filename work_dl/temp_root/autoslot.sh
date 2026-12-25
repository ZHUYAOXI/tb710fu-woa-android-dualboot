#!/system/bin/sh
# TB710FU in-device switch to Windows.
# Triggers (either one works):
#   1) long-press VOLUME_DOWN for 3 seconds
#   2) Android app "切 Windows" writes app-private external marker:
#      /sdcard/Android/data/com.tb710fu.switchwin/files/.tb710fu_switch
#      (legacy /sdcard/.tb710fu_switch is still accepted as fallback)
# TimerRoot fake-root is a race-prone kernel exploit; on failure the kernel
# stays polluted (SELinux permissive, held fake cred page). We record a retry
# counter and reboot to clean, then automatically re-attempt on next boot.
LOG=/data/local/tmp/to_win.log
MARKER=/sdcard/Android/data/com.tb710fu.switchwin/files/.tb710fu_switch
MARKER_LEGACY=/sdcard/.tb710fu_switch
TRIG=/data/local/tmp/.autoslot_trig
RETRY=/data/local/tmp/.autoslot_retry
MAX_RETRY=6
exec >> "$LOG" 2>&1
echo "==== $(date) in-device switch service start uid=$(id -u) ctx=$(cat /proc/self/attr/current) ===="
sleep 10
rm -f "$TRIG"

# Auto-retry after a failed root stage (reboot already cleaned the kernel).
if [ -f "$RETRY" ]; then
  N=$(cat "$RETRY" 2>/dev/null)
  case "$N" in ''|*[!0-9]*) N=0 ;; esac
  if [ "$N" -ge "$MAX_RETRY" ]; then
    echo "==== $(date) auto retry exhausted ($N), waiting for manual trigger ===="
    rm -f "$RETRY"
  else
    echo "==== $(date) auto retry #$((N+1)) after failed root stage ===="
    : > "$TRIG"
  fi
fi

# App marker watcher (background): only accept markers written after service
# start (BOOT_TS - 2s), so a leftover marker can never trigger immediately.
BOOT_TS=$(date +%s)
(
  while true; do
    HIT=""
    for M in "$MARKER" "$MARKER_LEGACY"; do
      [ -f "$M" ] || continue
      MT=$(stat -c %Y "$M" 2>/dev/null)
      [ -n "$MT" ] || continue
      [ "$MT" -ge $((BOOT_TS - 2)) ] || continue
      HIT="$M (mtime=$MT)"
      break
    done
    if [ -n "$HIT" ]; then
      echo "$(date) APP marker seen: $HIT"
      echo "$(date)" > "$TRIG"
      break
    fi
    sleep 1
  done
) &

# Key watcher: emit "TRIGGER" on VOLUME_DOWN long press >= 3s.
( for f in /dev/input/event*; do getevent -t "$f" 2>/dev/null & done; wait ) | awk '
/0001 0072 00000001/ { if (t0 == "") { split($2, a, "."); t0 = a[1]*1000 + substr(a[2],1,3) } }
/0001 0072 00000000/ {
  if (t0 != "") {
    split($2, a, "."); t1 = a[1]*1000 + substr(a[2],1,3)
    if (t1 - t0 >= 3000) { print "TRIGGER"; exit }
    t0 = ""
  }
}
' | while read -r word; do
  [ "$word" = "TRIGGER" ] || continue
  echo "==== $(date) VOLUME_DOWN long press -> switching to Windows ===="
  touch "$TRIG"
  break
done &

# Main loop: whichever trigger fires first wins.
while true; do
  if [ -f "$TRIG" ]; then
    rm -f "$TRIG"
    echo "==== $(date) switch request -> switching to Windows ===="
    /data/local/tmp/to_win_watch.sh &
    WATCH_PID=$!
    export KEEP_STAGE=1
    cd /data/local/tmp
    /data/local/tmp/timer --conf /data/local/tmp/timer.conf fake
    echo "==== $(date) timer returned rc=$? ===="
    wait $WATCH_PID
    # Reaching here means the device did NOT reboot into Windows:
    # TimerRoot failed to grant root. Reboot to clean kernel state and retry.
    N=0
    [ -f "$RETRY" ] && N=$(cat "$RETRY" 2>/dev/null)
    case "$N" in ''|*[!0-9]*) N=0 ;; esac
    N=$((N + 1))
    echo "$N" > "$RETRY"
    echo "==== $(date) switch did not reboot (attempt $N); rebooting to clean kernel state ===="
    reboot
    sleep 20
    break
  fi
  sleep 1
done

echo "==== $(date) in-device switch service ended ===="

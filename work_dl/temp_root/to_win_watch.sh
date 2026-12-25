#!/system/bin/sh
LOG=/data/local/tmp/to_win.log
exec >> "$LOG" 2>&1
echo "==== $(date) watcher start ===="
i=0
while [ $i -lt 25 ]; do
  if su -c id 2>/dev/null | grep -q 'uid=0'; then break; fi
  i=$((i+1)); sleep 1
done
if [ "$i" -ge 25 ]; then
  echo "==== $(date) watcher: root FAILED after 25s, abort (autoslot will reboot & retry) ===="
  exit 1
fi
echo "watcher: su available after ${i}s"
rm -f /data/local/tmp/.autoslot_retry
su -c 'service call android.hardware.boot.IBootControl/default 1'
su -c 'service call android.hardware.boot.IBootControl/default 9 i32 1'
su -c 'service call android.hardware.boot.IBootControl/default 1'
su -c 'pkill -9 -x timer; rm -f /data/local/tmp/rootd.sock; /data/local/tmp/ksud feature set su_compat 0'
echo "watcher cleanup rc=$?"
su -c id 2>&1 | head -1
echo "enforce=$(getenforce)"
echo "==== $(date) watcher done: rebooting to Windows ===="
reboot

#!/system/bin/sh
LOG=/data/local/tmp/autoslot.log
exec >> "$LOG" 2>&1
echo "==== $(date) watcher start ===="

# wait for KernelSU su to appear (worker's ksud late-load loads the LKM)
i=0
while [ $i -lt 180 ]; do
  if su -c id 2>/dev/null | grep -q 'uid=0'; then break; fi
  i=$((i+1)); sleep 1
done
echo "watcher: su available after ${i}s"

# call boot HAL: read, setActiveBootSlot(1)=B, read back
su -c 'service call android.hardware.boot.IBootControl/default 1'
su -c 'service call android.hardware.boot.IBootControl/default 9 i32 1'
su -c 'service call android.hardware.boot.IBootControl/default 1'

# cleanup: kill park timer/rootd, disable su_compat so root is gone
su -c 'pkill -9 -x timer; rm -f /data/local/tmp/rootd.sock; /data/local/tmp/ksud feature set su_compat 0'
echo "watcher cleanup rc=$?"

su -c id 2>&1 | head -1
echo "enforce=$(getenforce)"
echo "==== $(date) watcher done ===="

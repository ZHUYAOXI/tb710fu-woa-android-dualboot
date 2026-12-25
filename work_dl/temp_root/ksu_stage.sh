#!/system/bin/sh
LOG=/data/local/tmp/to_win.log
exec >> "$LOG" 2>&1
echo "==== $(date) ROOT STAGE uid=$(id -u) ctx=$(cat /proc/self/attr/current) ===="
id
/data/local/tmp/ksud late-load --kmi android14-6.1 --allow-shell
echo "late-load rc=$?"
i=0
while [ $i -lt 20 ]; do
  grep -q '^kernelsu ' /proc/modules && break
  i=$((i+1)); sleep 0.5
done
grep '^kernelsu ' /proc/modules

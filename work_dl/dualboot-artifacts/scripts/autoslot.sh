#!/system/bin/sh
LOG=/data/local/tmp/autoslot.log
exec >> "$LOG" 2>&1
echo "==== $(date) autoslot start uid=$(id -u) ctx=$(cat /proc/self/attr/current) ===="
sleep 10
/data/local/tmp/autoslot_watch.sh &
export KEEP_STAGE=1
cd /data/local/tmp
/data/local/tmp/timer --conf /data/local/tmp/timer.conf fake
echo "==== $(date) timer returned rc=$? ===="

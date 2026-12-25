#!/system/bin/sh
LOG=/data/local/tmp/to_win.log
exec >> "$LOG" 2>&1
echo "==== $(date) to_win start uid=$(id -u) ctx=$(cat /proc/self/attr/current) ===="
sleep 10
/data/local/tmp/to_win_watch.sh &
WATCH_PID=$!
export KEEP_STAGE=1
cd /data/local/tmp
/data/local/tmp/timer --conf /data/local/tmp/timer.conf fake
echo "==== $(date) timer returned rc=$? ===="
wait $WATCH_PID

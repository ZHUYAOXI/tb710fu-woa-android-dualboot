#!/system/bin/sh
LOG=/data/local/tmp/autoslot.log
exec >> "$LOG" 2>&1
echo "==== $(date) ROOT STAGE uid=$(id -u) ctx=$(cat /proc/self/attr/current) ===="
id

# 1) load KernelSU LKM via ksud late-load (proven to work on this kernel)
/data/local/tmp/ksud late-load --kmi android14-6.1 --allow-shell
echo "late-load rc=$?"
i=0
while [ $i -lt 20 ]; do
  grep -q '^kernelsu ' /proc/modules && break
  i=$((i+1)); sleep 0.5
done
grep '^kernelsu ' /proc/modules

# 2) use KernelSU su (u:r:ksu:s0) to call the boot HAL
su -c 'service call android.hardware.boot.IBootControl/default 1'
su -c 'service call android.hardware.boot.IBootControl/default 9 i32 1'
su -c 'service call android.hardware.boot.IBootControl/default 1'

# 3) cleanup: unload KernelSU, kill the parked timer/rootd, restore SELinux enforcing
su -c 'rmmod kernelsu'
echo "rmmod rc=$?"
grep '^kernelsu ' /proc/modules
pkill -9 -f '/data/local/tmp/timer'
echo 1 > /sys/fs/selinux/enforce
echo "==== $(date) ROOT STAGE done ===="

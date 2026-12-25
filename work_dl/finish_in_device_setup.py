"""一步完成：等 9008 → 刷 A 槽 autoslot 构件 → 等 Android → push 触发脚本并启动服务。"""
import os
import subprocess
import sys
import time

sys.path.insert(0, r"D:\shuaji\work_dl")
import dualboot_switch as ds
import deploy_in_device_switch as dep

ADB = ds.ADB
FILES = ["timer", "ksud", "timer.conf", "ksu_stage.sh", "to_win_watch.sh", "autoslot.sh"]
SRC = r"D:\shuaji\work_dl\temp_root"


def adb(args, timeout=20):
    return subprocess.run([ADB] + args, capture_output=True, text=True, timeout=timeout)


def main():
    if not ds.wait_9008(180):
        print("9008 not ready in 180s", flush=True)
        return 1
    rc = dep.main()
    if rc != 0:
        return rc

    t = time.time()
    while time.time() - t < 180:
        try:
            r = adb(["devices"], timeout=8)
            if "YOUR_ADB_SERIAL\tdevice" in r.stdout:
                print("ANDROID adb ready after %.1fs" % (time.time() - t), flush=True)
                break
        except Exception:
            pass
        time.sleep(2)
    else:
        print("Android adb not ready in 180s", flush=True)
        return 1

    # 用 adb push 时禁用 Git Bash 路径转换（本脚本由原生 Python 启动，无转换问题）
    for f in FILES:
        r = adb(["push", os.path.join(SRC, f), "/data/local/tmp/" + f], timeout=60)
        assert r.returncode == 0, (f, r.stdout, r.stderr)
    r = adb(["shell", "chmod 755 /data/local/tmp/timer /data/local/tmp/ksud "
                      "/data/local/tmp/ksu_stage.sh /data/local/tmp/to_win_watch.sh "
                      "/data/local/tmp/autoslot.sh; rm -f /data/local/tmp/to_win.log; "
                      "setprop ctl.start autoslot; sleep 1; ps -A | grep -E 'autoslot|getevent' | head -5"], timeout=30)
    print("DEPLOY OUTPUT:\n" + r.stdout.strip(), flush=True)
    print("=== READY: long-press VOLUME_DOWN 3s on Android to switch to Windows ===", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

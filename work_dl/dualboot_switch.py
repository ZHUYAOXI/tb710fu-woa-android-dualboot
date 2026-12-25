"""TB710FU 双系统一键切换（mac 式双 GPT 视图）。

用法：
  python dualboot_switch.py android   # 从 Windows/UniXNU 侧切到原厂 Android（A 槽）
  python dualboot_switch.py windows   # 从 Android 侧切到 UniXNU + Windows 11（B 槽）

两套经验证的状态只差 4 个 GPT 区域 + bBootLunEn + misc，分区数据一律不动：
  Android(A): LUN4=原厂 State A, LUN0=自定义GUID State A(64GiB userdata + w_esp/windows), bBootLunEn=1
  Windows(B): LUN4=b2 State B,    LUN0=标准GUID   State B(64GiB userdata + w_esp/windows), bBootLunEn=2
"""
import os
import struct
import sys
import time
import subprocess

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession
from fix_b_trust import read_gpt

OUT = r"D:\shuaji\work_dl\build"
ADB = r"D:\shuaji\work_dl\platform-tools\adb.exe"
KIT_PY = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\runtime\windows-x64\python\python.exe"

L0_BACKUP_ENT = 61390843
L0_BACKUP_HDR = 61390847
L4_BACKUP_HDR = 1048575
L4_BACKUP_ENT = 1048571

STATES = {
    "android": {
        "l4": ("l4_stock_ent.bin", "l4_stock_hp.bin", "l4_stock_hb.bin"),
        "l0": ("l0_ent_a_custom.bin", "l0_hp_a_custom.bin", "l0_hb_a_custom.bin"),
        "boot_lun": 1,
        "note": "RESET into A slot (stock Android + custom-GUID dual LUN0)",
    },
    "windows": {
        "l4": ("l4_ent_b2.bin", "l4_hp_b2.bin", "l4_hb_b2.bin"),
        "l0": ("l0_ent_b.bin", "l0_hp_b.bin", "l0_hb_b.bin"),
        "boot_lun": 2,
        "note": "RESET into B slot (UniXNU UEFI -> Windows 11)",
    },
}


def wait_9008(timeout=90):
    ps = ("Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match "
          "'VID_05C6&PID_9008' } | Select-Object -ExpandProperty InstanceId")
    t = time.time()
    while time.time() - t < timeout:
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                               capture_output=True, text=True, timeout=8)
            if "VID_05C6&PID_9008" in r.stdout:
                print("9008 READY after %.1fs" % (time.time() - t), flush=True)
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def adb_available():
    try:
        r = subprocess.run([ADB, "devices"], capture_output=True, text=True, timeout=6)
        return "YOUR_ADB_SERIAL\tdevice" in r.stdout
    except Exception:
        return False


def trigger_edl(target):
    if target == "android" or (target == "windows" and not adb_available()):
        # 从 Windows/UniXNU 菜单（COM6）轮询等待后用串口 edl 命令进 9008
        import serial
        t0 = time.time()
        sent = False
        while time.time() - t0 < 420:
            try:
                s = serial.Serial("COM6", 115200, timeout=0.3)
                time.sleep(0.3)
                s.reset_input_buffer()
                s.write(b"edl\r\n")
                t = time.time()
                out = b""
                while time.time() - t < 2:
                    try:
                        d = s.read(4096)
                        if d:
                            out += d
                        else:
                            break
                    except Exception:
                        break
                print("UEFI serial edl:", out.decode("utf-8", "replace").strip(), flush=True)
                try:
                    s.close()
                except Exception:
                    pass
                sent = True
                break
            except Exception:
                time.sleep(0.5)
        if not sent:
            print("UEFI COM6 not seen in 420s; waiting for manual 9008", flush=True)
    else:
        # 从 Android 桌面直接用 adb reboot edl
        try:
            r = subprocess.run([ADB, "reboot", "edl"], capture_output=True, text=True, timeout=8)
            print("adb reboot edl:", (r.stdout + r.stderr).strip(), flush=True)
        except Exception as e:
            print("adb reboot edl unavailable (%s), waiting for manual 9008" % e, flush=True)


def connect():
    for attempt in range(8):
        try:
            return EdlSession(ack_timeout=120)
        except Exception as e:
            print("9008 connect attempt %d failed: %s" % (attempt + 1, str(e)[:120]), flush=True)
            time.sleep(2)
    raise RuntimeError("无法连接 9008，请冷关机后按住音量+插 USB 重进 9008")


def write_gpt_set(sess, lun, files, backup_ent, backup_hdr):
    ent, hp, hb = [open(os.path.join(OUT, f), "rb").read() for f in files]
    sess.write_bytes_and_verify(lun, 2, ent, "LUN%d primary entries" % lun)
    sess.write_bytes_and_verify(lun, backup_ent, ent, "LUN%d backup entries" % lun)
    sess.write_bytes_and_verify(lun, 1, hp, "LUN%d primary header" % lun)
    sess.write_bytes_and_verify(lun, backup_hdr, hb, "LUN%d backup header" % lun)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in STATES:
        print("usage: python dualboot_switch.py android|windows")
        return 2
    target = sys.argv[1]
    cfg = STATES[target]
    print("=== switch target: %s ===" % target, flush=True)
    if not wait_9008(2):
        trigger_edl(target)
    if not wait_9008(90):
        print("请手动进 9008（长按电源15-20秒冷关机 -> 按住音量+插USB），然后重跑本脚本", flush=True)
        return 1

    sess = connect()
    try:
        l0, l0h = read_gpt(sess, 0)
        l4, l4h = read_gpt(sess, 4)
        assert l0h["alt_lba"] == L0_BACKUP_HDR and l4h["alt_lba"] == L4_BACKUP_HDR
        b_ent4 = struct.unpack_from("<Q", sess.read_sectors(4, L4_BACKUP_HDR, 1), 72)[0]
        assert b_ent4 == L4_BACKUP_ENT, "unexpected LUN4 backup entries %d" % b_ent4
        print("BEFORE: LUN4 boot_a=0x%02x boot_b=0x%02x | LUN0 vbmeta_system_a=0x%02x b=0x%02x w_esp=%s windows=%s" % (
            l4["boot_a"]["byte54"], l4["boot_b"]["byte54"],
            l0["vbmeta_system_a"]["byte54"], l0["vbmeta_system_b"]["byte54"],
            l0["w_esp"]["type_guid"], l0["windows"]["type_guid"]), flush=True)

        write_gpt_set(sess, 4, cfg["l4"], L4_BACKUP_ENT, L4_BACKUP_HDR)
        write_gpt_set(sess, 0, cfg["l0"], L0_BACKUP_ENT, L0_BACKUP_HDR)
        sess.write_bytes_and_verify(0, l0["misc"]["start"], bytes(4096 * 256), "misc 1MiB zero")
        sess.set_boot_lun(cfg["boot_lun"])

        l0c, _ = read_gpt(sess, 0)
        l4c, _ = read_gpt(sess, 4)
        print("AFTER:  LUN4 boot_a=0x%02x boot_b=0x%02x | LUN0 userdata=%d..%d w_esp=%s windows=%s" % (
            l4c["boot_a"]["byte54"], l4c["boot_b"]["byte54"],
            l0c["userdata"]["start"], l0c["userdata"]["last"],
            l0c["w_esp"]["type_guid"], l0c["windows"]["type_guid"]), flush=True)
        print(cfg["note"], flush=True)
        sess.reset()
        time.sleep(2)
    finally:
        sess.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

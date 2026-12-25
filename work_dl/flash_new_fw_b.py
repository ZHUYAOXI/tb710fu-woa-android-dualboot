"""把含设备内切表逻辑的新 UniXNU 固件刷入 B 槽 boot_b，并确保 B 槽标准 GUID 表。"""
import os
import sys
import time

sys.path.insert(0, r"D:\shuaji\work_dl")
import dualboot_switch as ds
from edl_session import EdlSession
from fix_b_trust import read_gpt

OUT = ds.OUT


def main():
    print("=== flashing new UniXNU firmware to B slot ===", flush=True)
    if not ds.wait_9008(60):
        print("9008 not ready", flush=True)
        return 1
    sess = ds.connect()
    try:
        l0, _ = read_gpt(sess, 0)
        l4, _ = read_gpt(sess, 4)
        boot_b = l4["boot_b"]["start"]
        print("boot_b LBA=%d size_sectors=%d" % (boot_b, l4["boot_b"]["last"] - boot_b + 1), flush=True)
        sess.write_and_verify(4, boot_b, os.path.join(OUT, "unixnu_boot_gz.img"), "boot_b = new UniXNU FD")

        cfg = ds.STATES["windows"]
        ds.write_gpt_set(sess, 4, cfg["l4"], ds.L4_BACKUP_ENT, ds.L4_BACKUP_HDR)
        ds.write_gpt_set(sess, 0, cfg["l0"], ds.L0_BACKUP_ENT, ds.L0_BACKUP_HDR)
        sess.write_bytes_and_verify(0, l0["misc"]["start"], bytes(4096 * 256), "misc 1MiB zero")
        sess.set_boot_lun(2)
        print("RESET into B slot (new UniXNU firmware)...", flush=True)
        sess.reset()
        time.sleep(2)
    finally:
        sess.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

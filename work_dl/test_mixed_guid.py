"""单变量验证：LUN0 混合 TypeGUID（w_esp=标准ESP, windows=自定义），不动固件/分区数据。
用法：python test_mixed_guid.py android|windows
"""
import os
import sys
import time

sys.path.insert(0, r"D:\shuaji\work_dl")
import dualboot_switch as ds
from edl_session import EdlSession
from fix_b_trust import read_gpt

OUT = ds.OUT

STATES = {
    "android": {
        "l4": ("l4_stock_ent.bin", "l4_stock_hp.bin", "l4_stock_hb.bin"),
        "l0": ("l0_ent_a_mixed.bin", "l0_hp_a_mixed.bin", "l0_hb_a_mixed.bin"),
        "boot_lun": 1,
        "note": "RESET into A slot with MIXED GUID LUN0",
    },
    "windows": {
        "l4": ("l4_ent_b2.bin", "l4_hp_b2.bin", "l4_hb_b2.bin"),
        "l0": ("l0_ent_b_mixed.bin", "l0_hp_b_mixed.bin", "l0_hb_b_mixed.bin"),
        "boot_lun": 2,
        "note": "RESET into B slot with MIXED GUID LUN0",
    },
}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in STATES:
        print("usage: python test_mixed_guid.py android|windows")
        return 2
    target = sys.argv[1]
    cfg = STATES[target]
    print("=== MIXED GUID test target: %s ===" % target, flush=True)
    if not ds.wait_9008(2):
        ds.trigger_edl(target)
    if not ds.wait_9008(90):
        print("9008 not ready", flush=True)
        return 1
    sess = ds.connect()
    try:
        l0, l0h = read_gpt(sess, 0)
        assert l0h["alt_lba"] == ds.L0_BACKUP_HDR
        print("BEFORE: w_esp=%s windows=%s" % (l0["w_esp"]["type_guid"], l0["windows"]["type_guid"]), flush=True)
        ds.write_gpt_set(sess, 4, cfg["l4"], ds.L4_BACKUP_ENT, ds.L4_BACKUP_HDR)
        ds.write_gpt_set(sess, 0, cfg["l0"], ds.L0_BACKUP_ENT, ds.L0_BACKUP_HDR)
        sess.write_bytes_and_verify(0, l0["misc"]["start"], bytes(4096 * 256), "misc 1MiB zero")
        sess.set_boot_lun(cfg["boot_lun"])
        l0c, _ = read_gpt(sess, 0)
        print("AFTER:  w_esp=%s windows=%s userdata=%d..%d" % (
            l0c["w_esp"]["type_guid"], l0c["windows"]["type_guid"],
            l0c["userdata"]["start"], l0c["userdata"]["last"]), flush=True)
        print(cfg["note"], flush=True)
        sess.reset()
        time.sleep(2)
    finally:
        sess.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

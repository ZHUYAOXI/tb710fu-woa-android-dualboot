"""只读诊断：核对 9008 下 LUN0/LUN4 GPT、misc 与当前槽位态。绝不写设备、不 reset。"""
import os
import sys
import uuid

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession
from fix_b_trust import read_gpt

OUT = r"D:\shuaji\work_dl\build"


def guid_str(hex_le):
    return str(uuid.UUID(bytes_le=bytes.fromhex(hex_le)))


def cmp_file(sess, lun, lba, fname):
    p = os.path.join(OUT, fname)
    if not os.path.isfile(p):
        return "MISSING"
    ref = open(p, "rb").read()
    got = sess.read_sectors(lun, lba, len(ref) // 4096)
    return "MATCH" if got == ref else "DIFF"


def main():
    s = EdlSession(ack_timeout=120)
    try:
        l0, h0 = read_gpt(s, 0)
        l4, h4 = read_gpt(s, 4)
        print("=== LUN0 ===")
        for k in ("super", "userdata", "w_esp", "windows", "misc"):
            if k in l0:
                p = l0[k]
                print(f"  {k:10s} {p['start']}..{p['last']} attr=0x{p['byte54']:02x} type={guid_str(p['type_guid'])}")
        print("=== LUN4 ===")
        for k in ("boot_a", "boot_b", "vbmeta_a", "vbmeta_b", "abl_a", "abl_b", "init_boot_a"):
            if k in l4:
                p = l4[k]
                print(f"  {k:12s} {p['start']}..{p['last']} attr=0x{p['byte54']:02x} inactive={p['inactive']}")
        print("=== GPT TABLE MATCH ===")
        print("  WINDOWS LUN0 entries(2,61390843):", cmp_file(s, 0, 2, "l0_ent_b.bin"), cmp_file(s, 0, 61390843, "l0_ent_b.bin"))
        print("  WINDOWS LUN0 hdr(1,61390847):", cmp_file(s, 0, 1, "l0_hp_b.bin"), cmp_file(s, 0, 61390847, "l0_hb_b.bin"))
        print("  WINDOWS LUN4 entries(2,1048571):", cmp_file(s, 4, 2, "l4_ent_b2.bin"), cmp_file(s, 4, 1048571, "l4_ent_b2.bin"))
        print("  WINDOWS LUN4 hdr(1,1048575):", cmp_file(s, 4, 1, "l4_hp_b2.bin"), cmp_file(s, 4, 1048575, "l4_hb_b2.bin"))
        print("  ANDROID  LUN0 entries:", cmp_file(s, 0, 2, "l0_ent_a_custom.bin"))
        print("  ANDROID  LUN4 entries:", cmp_file(s, 4, 2, "l4_stock_ent.bin"))
        misc = s.read_sectors(0, l0["misc"]["start"], 32)
        print("=== MISC ===")
        print("  first 128KiB all-zero:", all(b == 0 for b in misc))
        print("  BCB magic:", misc[:4])
        print("=== READ-ONLY CHECK DONE (no writes, no reset) ===")
    finally:
        s.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

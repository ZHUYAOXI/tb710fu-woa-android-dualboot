"""按 mac 双系统同款模型重排 A/B 槽：Android=_a，UniXNU UEFI+Windows=_b。

参考 _repos/dualboot_src/docs/02-dualboot.md：
  - A 槽：原厂 519 Android (boot_a 原厂 + vbmeta_a testkey 顶层 / OEM 链 + vbmeta_system_a 原厂)
  - B 槽：UniXNU UEFI 菜单 (boot_b = 重编 FD 载体) + Windows 11 (w_esp 上的 Mu)
  - abl_a / abl_b 均为 CN279（只信任 AOSP testkey）
  - LUN0 分区布局不动：super 原厂、userdata 64GiB、w_esp、windows 全保留
  - 收尾写入 State B GPT + bBootLunEn=2 + misc 清零 -> 复位进 UniXNU UEFI 菜单
  - 菜单「启动安卓」(DoSlotSwitch) 会切 State A GPT + bBootLunEn=1 -> ABL 直启原厂 Android
"""
import os, sys, struct, time

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession, file_sha256
from fix_b_trust import read_gpt

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
BK  = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"
ST  = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage"

ABL_CN279 = os.path.join(ST, "abl_a_cn279.img")
AND_BOOT_A = os.path.join(BK, "boot_a.bin")
AND_VBMETA_A = os.path.join(OUT, "vbmeta_a_testkey.img")
AND_VBMETA_SYSTEM_A = os.path.join(BK, "vbmeta_system_a.bin")
UEFI_BOOT_B = os.path.join(OUT, "unixnu_boot_gz.img")
UEFI_VBMETA_B = os.path.join(OUT, "vbmeta_b_full_unixnu_v2.img")
UEFI_VBMETA_SYSTEM_B = os.path.join(OUT, "vbmeta_system_b_testkey.img")


def main():
    for p in (ABL_CN279, AND_BOOT_A, AND_VBMETA_A, AND_VBMETA_SYSTEM_A,
              UEFI_BOOT_B, UEFI_VBMETA_B, UEFI_VBMETA_SYSTEM_B):
        assert os.path.isfile(p), "missing " + p

    # 确认 boot_b 载体符合 Tb710fuSlotDetectUefiSlot 的 UEFI 判定 (kernel_size<4MiB, ramdisk_size=0)
    hdr = open(UEFI_BOOT_B, "rb").read(4096)
    ks, rs = struct.unpack_from("<II", hdr, 8)
    assert hdr[:8] == b"ANDROID!" and ks < 4 * 1024 * 1024 and rs == 0, (ks, rs)

    sess = EdlSession(ack_timeout=120)
    try:
        l0, l0h = read_gpt(sess, 0)
        l4, l4h = read_gpt(sess, 4)
        print("=== BEFORE (mac-style relayout) ===", flush=True)
        for k in ("boot_a", "boot_b", "vbmeta_a", "vbmeta_b", "abl_a", "abl_b"):
            v = l4[k]
            print("  LUN4 %-10s LBA=%-8d byte54=0x%02x" % (k, v["start"], v["byte54"]), flush=True)
        for k in ("vbmeta_system_a", "vbmeta_system_b", "userdata", "w_esp", "windows"):
            v = l0[k]
            print("  LUN0 %-16s LBA=%-8d sectors=%-9d byte54=0x%02x" % (
                k, v["start"], v["sectors"], v["byte54"]), flush=True)

        # 1) A 槽 = 原厂 Android 519 + testkey 顶层 vbmeta_a（OEM 子链）
        sess.write_and_verify(4, l4["boot_a"]["start"], AND_BOOT_A, "boot_a = stock Android 519")
        sess.write_and_verify(4, l4["vbmeta_a"]["start"], AND_VBMETA_A, "vbmeta_a = testkey top / OEM chains")
        sess.write_and_verify(4, l4["abl_a"]["start"], ABL_CN279, "abl_a = CN279")

        # 2) B 槽 = UniXNU UEFI（重编 FD）+ testkey 全链 vbmeta_b
        sess.write_and_verify(4, l4["boot_b"]["start"], UEFI_BOOT_B, "boot_b = UniXNU UEFI (rebuilt FD)")
        sess.write_and_verify(4, l4["vbmeta_b"]["start"], UEFI_VBMETA_B, "vbmeta_b = full 23 desc testkey")
        sess.write_and_verify(4, l4["abl_b"]["start"], ABL_CN279, "abl_b = CN279")

        # 3) LUN0 vbmeta_system：A 原厂 OEM、B testkey，rb 均为 1788566400
        sess.write_and_verify(0, l0["vbmeta_system_a"]["start"], AND_VBMETA_SYSTEM_A, "vbmeta_system_a = stock OEM")
        sess.write_and_verify(0, l0["vbmeta_system_b"]["start"], UEFI_VBMETA_SYSTEM_B, "vbmeta_system_b = testkey rb=1788566400")

        # 4) 清 misc（不改 metadata / userdata / w_esp / windows / super）
        sess.write_bytes_and_verify(0, l0["misc"]["start"], bytes(4096 * 256), "misc 1MiB zero")

        # 5) GPT -> State B（当前启动 UniXNU UEFI 菜单），先 entries 后 headers
        alt4 = l4h["alt_lba"]
        assert alt4 == 1048575
        b_ent4 = struct.unpack_from("<Q", sess.read_sectors(4, alt4, 1), 72)[0]
        assert b_ent4 == 1048571
        sess.write_bytes_and_verify(4, 2, open(os.path.join(OUT, "l4_ent_b.bin"), "rb").read(), "LUN4 primary entries State B")
        sess.write_bytes_and_verify(4, b_ent4, open(os.path.join(OUT, "l4_ent_b.bin"), "rb").read(), "LUN4 backup entries State B")
        sess.write_bytes_and_verify(4, 1, open(os.path.join(OUT, "l4_hp_b.bin"), "rb").read(), "LUN4 primary header State B")
        sess.write_bytes_and_verify(4, alt4, open(os.path.join(OUT, "l4_hb_b.bin"), "rb").read(), "LUN4 backup header State B")

        sess.write_bytes_and_verify(0, 2, open(os.path.join(OUT, "l0_ent_b.bin"), "rb").read(), "LUN0 primary entries State B")
        sess.write_bytes_and_verify(0, 61390843, open(os.path.join(OUT, "l0_ent_b.bin"), "rb").read(), "LUN0 backup entries State B")
        sess.write_bytes_and_verify(0, 1, open(os.path.join(OUT, "l0_hp_b.bin"), "rb").read(), "LUN0 primary header State B")
        sess.write_bytes_and_verify(0, 61390847, open(os.path.join(OUT, "l0_hb_b.bin"), "rb").read(), "LUN0 backup header State B")

        l4c, _ = read_gpt(sess, 4)
        l0c, _ = read_gpt(sess, 0)
        assert l4c["boot_b"]["byte54"] == 0x7f and l4c["boot_a"]["byte54"] == 0x3a
        assert l0c["vbmeta_system_b"]["byte54"] == 0x04 and l0c["vbmeta_system_a"]["byte54"] == 0x00
        print("=== ALL WRITES VERIFIED: State B active (UEFI + Windows), Android on A ===", flush=True)
        sess.set_boot_lun(2)
        print("RESET into B slot (UniXNU UEFI menu)...", flush=True)
        sess.reset()
        time.sleep(2)
    finally:
        sess.close()


if __name__ == "__main__":
    main()

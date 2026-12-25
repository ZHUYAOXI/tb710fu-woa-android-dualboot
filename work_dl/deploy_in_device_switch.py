"""部署 mac 式临时 root 到 A 槽，实现设备内一键切回 Windows（不依赖 adb/电脑）。

需要设备已在干净 9008。写入：
  abl_a      = CN279（信任 testkey vbmeta_a）
  init_boot_a= dualboot-artifacts/artifacts/init_boot_debug.img
  odm        = dualboot-artifacts/artifacts/odm_autoslot_data.img（3 extents，含 autoslot.rc）
  vbmeta_a   = dualboot-artifacts/artifacts/vbmeta_autoslot.img（最后写）
  LUN4/LUN0  = Android 态两套 GPT + misc 清零 + bBootLunEn=1，复位进 A 槽
"""
import os
import sys
import time

sys.path.insert(0, r"D:\shuaji\work_dl")
import dualboot_switch as ds
from edl_session import EdlSession
from fix_b_trust import read_gpt

BK = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"
ART = r"D:\shuaji\work_dl\dualboot-artifacts\artifacts"
ODM_IMG = os.path.join(ART, "odm_autoslot_data.img")
VB_IMG = os.path.join(ART, "vbmeta_autoslot.img")
IB_IMG = os.path.join(ART, "init_boot_debug.img")
ABL_CN279 = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage\abl_a_cn279.img"


def main():
    print("=== deploy in-device temporary root (mac autoslot style) ===", flush=True)
    for p in (ODM_IMG, VB_IMG, IB_IMG, ABL_CN279):
        assert os.path.isfile(p), p
    odm = open(ODM_IMG, "rb").read()
    assert len(odm) == 1585152

    if not ds.wait_9008(60):
        print("9008 not ready", flush=True)
        return 1
    sess = ds.connect()
    try:
        l0, _ = read_gpt(sess, 0)
        l4, _ = read_gpt(sess, 4)
        super_start = l0["super"]["start"]
        print("super LUN0 start LBA=%d" % super_start, flush=True)

        # 1) abl_a = CN279（信任 testkey 顶层 vbmeta_a）
        sess.write_and_verify(4, l4["abl_a"]["start"], ABL_CN279, "abl_a = CN279")

        # 2) init_boot_a = init_boot_debug.img（匹配 vbmeta_autoslot 的 hash 描述符）
        sess.write_and_verify(4, l4["init_boot_a"]["start"], IB_IMG, "init_boot_a = debug")

        # 3) odm 3 extents（super 内，512B td 偏移）
        ext = [(3032, 2048), (48, 29616304), (16, 34380960)]
        pos = 0
        for ns, td in ext:
            n = ns * 512
            chunk = odm[pos:pos + n]
            assert len(chunk) == n
            lba = super_start + td // 8
            sess.write_bytes_and_verify(0, lba, chunk, "odm extent %d @ LBA %d" % (n, lba))
            pos += n
        assert pos == len(odm)

        # 4) vbmeta_a 必须最后写（AVB 链尾）
        sess.write_and_verify(4, l4["vbmeta_a"]["start"], VB_IMG, "vbmeta_a = autoslot (testkey)")

        # 5) Android 态 GPT + 清 misc + boot LUN=1
        cfg = ds.STATES["android"]
        ds.write_gpt_set(sess, 4, cfg["l4"], ds.L4_BACKUP_ENT, ds.L4_BACKUP_HDR)
        ds.write_gpt_set(sess, 0, cfg["l0"], ds.L0_BACKUP_ENT, ds.L0_BACKUP_HDR)
        sess.write_bytes_and_verify(0, l0["misc"]["start"], bytes(4096 * 256), "misc 1MiB zero")
        sess.set_boot_lun(1)
        print("RESET into A slot (Android + autoslot rc)...", flush=True)
        sess.reset()
        time.sleep(2)
    finally:
        sess.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

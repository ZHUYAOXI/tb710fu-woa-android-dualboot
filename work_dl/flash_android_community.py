import os, sys, struct, hashlib, time, subprocess

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession
from fix_b_trust import read_gpt

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
BK = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"
FB = os.path.join(WORK, "platform-tools", "fastboot.exe")
ADB = os.path.join(WORK, "platform-tools", "adb.exe")


def main():
    sess = EdlSession(ack_timeout=120)
    try:
        l0, _ = read_gpt(sess, 0)
        l4, l4h = read_gpt(sess, 4)
        print("=== BEFORE FLASH (community testkey bootchain, stock LUN4 GPT) ===", flush=True)
        for k in ('boot_a', 'boot_b', 'vbmeta_a', 'vbmeta_b', 'abl_a', 'abl_b'):
            v = l4[k]
            print("  %-10s LBA=%-8d byte54=0x%02x inactive=%s" % (k, v['start'], v['byte54'], v['inactive']), flush=True)
        print("  LUN0 vbmeta_system_a=0x%02x vbmeta_system_b=0x%02x" % (
            l0['vbmeta_system_a']['byte54'], l0['vbmeta_system_b']['byte54']), flush=True)

        # 0. ensure abl_a is CN279 (trusts testkey), check abl_b too
        cn = os.path.join(OUT, 'abl_b_cn279.img')
        for part in ('abl_a', 'abl_b'):
            try:
                sess.verify_range_chunks(4, l4[part]['start'], os.path.getsize(cn), cn, label="%s = CN279" % part)
            except Exception as e:
                print("[FIX] %s != CN279 (%s) -> writing CN279" % (part, e), flush=True)
                sess.write_and_verify(4, l4[part]['start'], cn, "%s = CN279" % part)

        # 1. boot_a := stock 519 kernel re-signed with testkey (rloc=3, rb=1736035200)
        boot_img = os.path.join(OUT, 'boot_a_android_testkey.img')
        assert os.path.getsize(boot_img) == l4['boot_a']['bytes'] == 100663296
        sess.write_and_verify(4, l4['boot_a']['start'], boot_img, "boot_a = stock kernel testkey-signed")

        # 2. vbmeta_a := testkey signed; boot chain->testkey, recovery->OEM, vbmeta_system->testkey
        va = os.path.join(OUT, 'vbmeta_a_community.img')
        sess.write_bytes_and_verify(4, l4['vbmeta_a']['start'], open(va, 'rb').read(), "vbmeta_a = community testkey (boot/vbmeta_system->testkey, recovery->OEM)")

        # 3. vbmeta_system_a := stock descs, rb=1788566400, testkey signed
        vsa = os.path.join(OUT, 'vbmeta_system_a_testkey.img')
        sess.write_bytes_and_verify(0, l0['vbmeta_system_a']['start'], open(vsa, 'rb').read(), "vbmeta_system_a = testkey (rb=1788566400)")

        # 4. verify recovery_a still stock OEM (digest check only)
        rec = os.path.join(BK, 'recovery_a.bin')
        assert os.path.getsize(rec) == l4['recovery_a']['bytes'], (os.path.getsize(rec), l4['recovery_a']['bytes'])
        sess.verify_range_chunks(4, l4['recovery_a']['start'], os.path.getsize(rec), rec, label="recovery_a = stock OEM")

        # 5. write stock LUN4 GPT (original 519 attributes: boot_a=0x77 active, boot_b=0xf3)
        ent = open(os.path.join(OUT, 'l4_stock_ent.bin'), 'rb').read()
        hp = open(os.path.join(OUT, 'l4_stock_hp.bin'), 'rb').read()
        hb = open(os.path.join(OUT, 'l4_stock_hb.bin'), 'rb').read()
        alt4 = l4h['alt_lba']
        hb4 = sess.read_sectors(4, alt4, 1)
        b_ent4 = struct.unpack_from('<Q', hb4, 72)[0]
        assert alt4 == 1048575 and b_ent4 == 1048571
        sess.write_bytes_and_verify(4, 2, ent, "LUN4 primary entries STOCK (A active)")
        sess.write_bytes_and_verify(4, b_ent4, ent, "LUN4 backup entries STOCK")
        sess.write_bytes_and_verify(4, 1, hp, "LUN4 primary header STOCK")
        sess.write_bytes_and_verify(4, alt4, hb, "LUN4 backup header STOCK")
        l4c, _ = read_gpt(sess, 4)
        print("[OK] LUN4 stock GPT: boot_a byte54=0x%02x, boot_b=0x%02x, vbmeta_a inactive=%s" % (
            l4c['boot_a']['byte54'], l4c['boot_b']['byte54'], l4c['vbmeta_a']['inactive']), flush=True)
        assert l4c['boot_a']['byte54'] == 0x77 and l4c['boot_b']['byte54'] == 0xf3

        # 6. LUN0 State A ensure
        l0now, _ = read_gpt(sess, 0)
        if l0now['vbmeta_system_a']['byte54'] != 0x04 or l0now['vbmeta_system_b']['byte54'] != 0x00:
            print("[INFO] LUN0 not State A -> rewriting", flush=True)
            l0e = open(os.path.join(OUT, 'l0_ent_a.bin'), 'rb').read()
            l0hp = open(os.path.join(OUT, 'l0_hp_a.bin'), 'rb').read()
            l0hb = open(os.path.join(OUT, 'l0_hb_a.bin'), 'rb').read()
            sess.write_bytes_and_verify(0, 2, l0e, "LUN0 primary entries State A")
            sess.write_bytes_and_verify(0, 61390843, l0e, "LUN0 backup entries State A")
            sess.write_bytes_and_verify(0, 1, l0hp, "LUN0 primary header State A")
            sess.write_bytes_and_verify(0, 61390847, l0hb, "LUN0 backup header State A")
        else:
            print("[OK] LUN0 GPT already State A", flush=True)

        # 7. misc zero + boot LUN 1 + reset
        sess.write_bytes_and_verify(0, l0['misc']['start'], bytes(4096 * 256), "misc 1MiB zero")
        sess.set_boot_lun(1)
        print("ALL WRITES VERIFIED -> RESET INTO A SLOT (Android community bootchain)", flush=True)
        sess.reset()
        time.sleep(2)
    finally:
        sess.close()

    # watcher: usb ids / fastboot / adb for up to 600s
    t0 = time.time()
    last_check = 0
    while time.time() - t0 < 600:
        el = time.time() - t0
        if time.time() - last_check >= 10:
            last_check = time.time()
            def run(cmd):
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=6)
                    return r.stdout.strip().replace('\n', ' | ')
                except Exception as e:
                    return "err %r" % e
            ids = []
            try:
                import usb.core
                for d in usb.core.find(find_all=True):
                    if d.idVendor in (0x05c6, 0x18d1, 0x1209, 0x17ef, 0x2e8a, 0x2717):
                        ids.append("%04x:%04x" % (d.idVendor, d.idProduct))
            except Exception as e:
                ids = ["usberr:%r" % e]
            print("[T=%.0fs] usb=%s fastboot=[%s] adb=[%s]" % (
                el, ",".join(sorted(set(ids))), run([FB, "devices"]), run([ADB, "devices"])), flush=True)
        time.sleep(0.5)
    print("watcher done", flush=True)


if __name__ == '__main__':
    main()

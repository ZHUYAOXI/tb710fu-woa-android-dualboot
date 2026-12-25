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
        print("=== BEFORE RESTORE v2 (A-slot stock Android, testkey vbmeta_a) ===", flush=True)
        for k in ('boot_a', 'boot_b', 'vbmeta_a', 'vbmeta_b', 'abl_a', 'abl_b'):
            v = l4[k]
            print("  %-10s LBA=%-8d byte54=0x%02x inactive=%s" % (k, v['start'], v['byte54'], v['inactive']), flush=True)
        print("  LUN0 vbmeta_system_a=0x%02x vbmeta_system_b=0x%02x" % (
            l0['vbmeta_system_a']['byte54'], l0['vbmeta_system_b']['byte54']), flush=True)

        # 1. vbmeta_a := testkey-signed but with STOCK descriptors (OEM chain keys 8fcb864f11)
        #    CN279 ABL whitelist only trusts testkey (it has no OEM 8fcb.. key blob),
        #    so top-level vbmeta_a must be testkey-signed; chain keys stay OEM so stock
        #    boot_a / recovery_a / vbmeta_system_a (OEM-signed) validate.
        vbm = open(os.path.join(OUT, 'vbmeta_a_testkey.img'), 'rb').read()
        assert len(vbm) == 65536
        sess.write_bytes_and_verify(4, l4['vbmeta_a']['start'], vbm, "vbmeta_a = vbmeta_a_testkey.img (OEM chains, testkey signed)")

        # 2. verify boot_a is stock OEM 519 (digest compare, no rewrite)
        boot_a = os.path.join(BK, 'boot_a.bin')
        sess.verify_range_chunks(4, l4['boot_a']['start'], os.path.getsize(boot_a), boot_a, label="boot_a = stock OEM 519")

        # 3. LUN4 State A GPT (clear any unbootable bits set by red screen)
        ent = open(os.path.join(OUT, 'l4_ent_a.bin'), 'rb').read()
        hp = open(os.path.join(OUT, 'l4_hp_a.bin'), 'rb').read()
        hb = open(os.path.join(OUT, 'l4_hb_a.bin'), 'rb').read()
        alt4 = l4h['alt_lba']
        hb4 = sess.read_sectors(4, alt4, 1)
        b_ent4 = struct.unpack_from('<Q', hb4, 72)[0]
        assert alt4 == 1048575 and b_ent4 == 1048571
        sess.write_bytes_and_verify(4, 2, ent, "LUN4 primary entries State A")
        sess.write_bytes_and_verify(4, b_ent4, ent, "LUN4 backup entries State A")
        sess.write_bytes_and_verify(4, 1, hp, "LUN4 primary header State A")
        sess.write_bytes_and_verify(4, alt4, hb, "LUN4 backup header State A")
        l4c, _ = read_gpt(sess, 4)
        assert l4c['boot_a']['byte54'] == 0x7f and l4c['boot_b']['byte54'] == 0x3a
        print("[OK] LUN4 State A GPT: boot_a=0x7f active, boot_b=0x3a", flush=True)

        # 4. LUN0 State A if needed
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

        # 5. misc zero + boot LUN 1 + reset
        sess.write_bytes_and_verify(0, l0['misc']['start'], bytes(4096 * 256), "misc 1MiB zero")
        sess.set_boot_lun(1)
        print("ALL WRITES VERIFIED -> RESET INTO A SLOT (stock Android + testkey vbmeta_a)", flush=True)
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
                    if d.idVendor in (0x05c6, 0x18d1, 0x1209, 0x17ef, 0x2e8a):
                        ids.append("%04x:%04x" % (d.idVendor, d.idProduct))
            except Exception as e:
                ids = ["usberr:%r" % e]
            print("[T=%.0fs] usb=%s fastboot=[%s] adb=[%s]" % (
                el, ",".join(sorted(set(ids))), run([FB, "devices"]), run([ADB, "devices"])), flush=True)
        time.sleep(0.5)
    print("watcher done", flush=True)


if __name__ == '__main__':
    main()

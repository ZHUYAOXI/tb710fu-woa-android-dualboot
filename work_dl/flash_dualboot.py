import os, sys, json, struct, hashlib, time

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
STAGE = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage"
BK = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"

man = json.load(open(os.path.join(OUT, "layout_manifest.json")))
hashes = json.load(open(os.path.join(OUT, "build_hashes.json")))

def sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        while True:
            b = f.read(4 << 20)
            if not b: break
            h.update(b)
    return h.hexdigest()

def read_gpt(sess, lun):
    sec0 = sess.read_sectors(lun, 0, 1)  # protective MBR (don't write it)
    h = sess.read_sectors(lun, 1, 1)
    assert h[:8] == b"EFI PART", f"LUN{lun} GPT sig missing"
    hsz = struct.unpack_from('<I', h, 12)[0]
    ent_lba, = struct.unpack_from('<Q', h, 72)
    nent, esz = struct.unpack_from('<II', h, 80)
    total = (nent * esz + 4095) // 4096
    raw = sess.read_sectors(lun, ent_lba, total)
    parts = {}
    order = []
    for i in range(nent):
        e = raw[i*esz:(i+1)*esz]
        if e[:16] == bytes(16):
            continue
        nm = e[56:128].decode('utf-16le', 'ignore').split('\x00')[0]
        f, l = struct.unpack_from('<QQ', e, 32)
        parts[nm] = {
            'idx': i, 'start': f, 'last': l,
            'sectors': l - f + 1, 'bytes': (l - f + 1) * 4096,
            'byte54': e[54], 'type_le': e[:16].hex(), 'uniq_le': e[16:32].hex(),
        }
        order.append(nm)
    return {
        'header': h, 'header_lba': 1, 'alt_lba': struct.unpack_from('<Q', h, 32)[0],
        'ent_lba': ent_lba, 'nent': nent, 'esz': esz, 'parts': parts, 'order': order,
    }

def active_slot_from_lun4(l4):
    a = bool(l4['parts']['boot_a']['byte54'] & 0x04)
    b = bool(l4['parts']['boot_b']['byte54'] & 0x04)
    if a and not b: return '_a'
    if b and not a: return '_b'
    return None

UNIQUE = ('persist', 'frp', 'keystore', 'ssd', 'proinfo', 'lenovolock')

def main():
    logf = open(os.path.join(WORK, "flash_run.log"), "w", encoding="utf-8", buffering=1)
    def log(msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        logf.write(line + "\n")

    # Pre-verify local image hashes before touching device
    log("Verifying local artifact hashes...")
    for fn in ("boot_b_uboot.img", "vbmeta_b_testkey.img", "abl_b_cn279.img", "w_esp.raw"):
        assert sha_file(os.path.join(OUT, fn)) == hashes[fn], f"local hash changed on {fn}"
    udata_raw = os.path.join(STAGE, "userdata.raw")
    assert os.path.getsize(udata_raw) == 30064771072
    log("Local artifact hashes OK (userdata.raw checked size, sha256 computed at write time)")

    sess = EdlSession(ack_timeout=150)
    try:
        l0_before = read_gpt(sess, 0)
        l4_before = read_gpt(sess, 4)
        log(f"Initial slots: LUN4 active={active_slot_from_lun4(l4_before)}, boot_a byte54={l4_before['parts']['boot_a']['byte54']:#x}, boot_b byte54={l4_before['parts']['boot_b']['byte54']:#x}")

        # Confirm abl_a/vbmeta_a still stock & abl_b/vbmeta_b locations
        abl_a_g = l4_before['parts']['abl_a']
        # verify abl_a sha256 via device digest
        d_abla, _ = sess.get_digest(4, abl_a_g['start'], abl_a_g['sectors'])
        stock_abla_sha = sha_file(os.path.join(BK, "abl_a.bin"))
        assert d_abla == stock_abla_sha, f"live abl_a digest {d_abla} != stock {stock_abla_sha}"
        log("Live abl_a confirmed == stock 519 abl_a (untouched for Android _a)")

        # Record LUN0 original geometry for unique/super partitions
        keep_names = list(l0_before['parts'].keys())

        # ---- STEP 1: Write LUN0 new GPT (State B) entries then headers, LUN4 untouched ----
        log("STEP 1/7: Writing LUN0 new GPT (userdata=64GiB, w_esp=272MiB, windows=rest) ...")
        l0_ent_b = open(os.path.join(OUT, "l0_ent_b.bin"), "rb").read()
        l0_hp_b  = open(os.path.join(OUT, "l0_hp_b.bin"), "rb").read()
        l0_hb_b  = open(os.path.join(OUT, "l0_hb_b.bin"), "rb").read()
        b_ent0 = l0_before['header']  # backup entries LBA from live LUN0 backup header = 61390843
        L0_BENT = 61390843
        L0_BHDR = l0_before['alt_lba']
        assert L0_BHDR == 61390847

        sess.write_bytes_and_verify(0, 2, l0_ent_b, "LUN0 primary entries (state B)")
        sess.write_bytes_and_verify(0, L0_BENT, l0_ent_b, "LUN0 backup entries (state B)")
        sess.write_bytes_and_verify(0, 1, l0_hp_b, "LUN0 primary header (state B)")
        sess.write_bytes_and_verify(0, L0_BHDR, l0_hb_b, "LUN0 backup header (state B)")

        l0_after = read_gpt(sess, 0)
        assert set(l0_after['parts'].keys()) == set(keep_names) | {'w_esp', 'windows'}, "LUN0 partition set mismatch"
        for nm in keep_names:
            if nm == 'userdata':
                assert l0_after['parts'][nm]['start'] == l0_before['parts'][nm]['start']
                assert l0_after['parts'][nm]['bytes'] == 68719476736
                continue
            for k in ('start', 'bytes', 'type_le', 'uniq_le'):
                assert l0_after['parts'][nm][k] == l0_before['parts'][nm][k], f"original partition {nm} {k} changed!"
        p_we = l0_after['parts']['w_esp']
        p_win = l0_after['parts']['windows']
        assert (p_we['start'], p_we['bytes']) == (man['partitions_new_or_resized']['w_esp']['start_lba'], man['partitions_new_or_resized']['w_esp']['bytes'])
        assert (p_win['start'], p_win['bytes']) == (man['partitions_new_or_resized']['windows']['start_lba'], man['partitions_new_or_resized']['windows']['bytes'])
        log("STEP 1 OK: LUN0 GPT verified — all original partitions unchanged, userdata=64.0000GiB, w_esp/windows exact.")

        # ---- STEP 2: Write w_esp and windows images ----
        log("STEP 2/7: Writing w_esp (272 MiB FAT32) and windows (28 GiB NTFS image) ...")
        sess.write_and_verify(0, p_we['start'], os.path.join(OUT, "w_esp.raw"), label="w_esp")
        log("w_esp written & verified. Now writing 28 GiB Windows NTFS (this takes several minutes, stay plugged)...")
        sess.write_and_verify(0, p_win['start'], udata_raw, label="windows (userdata.raw 28GiB)")
        log("STEP 2 OK: w_esp and windows written and sha256 verified.")

        # ---- STEP 3: Write boot_b, vbmeta_b, abl_b on LUN4 ----
        log("STEP 3/7: Writing boot_b (patched U-Boot), vbmeta_b (testkey), abl_b (CN279) ...")
        for part, fn in (('boot_b', 'boot_b_uboot.img'), ('vbmeta_b', 'vbmeta_b_testkey.img'), ('abl_b', 'abl_b_cn279.img')):
            p = l4_before['parts'][part]
            path = os.path.join(OUT, fn)
            assert os.path.getsize(path) <= p['bytes']
            sess.write_and_verify(4, p['start'], path, label=part)
            # Extra raw-byte verify of first sectors for small partitions
            if part in ('vbmeta_b', 'abl_b'):
                back = sess.read_sectors(4, p['start'], os.path.getsize(path)//4096)
                assert back == open(path, 'rb').read(), f"{part} raw byte readback mismatch"
        log("STEP 3 OK: boot_b / vbmeta_b / abl_b written and verified.")

        # ---- STEP 4: Wipe metadata, userdata head, misc ----
        log("STEP 4/7: Wiping metadata (64 MiB), userdata first 64 MiB, misc (1 MiB) ...")
        z64 = os.path.join(WORK, "zero64m.bin")
        with open(z64, "wb") as f:
            f.truncate(64 << 20)
        p_meta = l0_after['parts']['metadata']
        sess.write_and_verify(0, p_meta['start'], z64, label="metadata wipe 64MiB")
        p_ud = l0_after['parts']['userdata']
        sess.write_and_verify(0, p_ud['start'], z64, label="userdata head wipe 64MiB")
        os.remove(z64)
        z1m = os.path.join(WORK, "zero1m.bin")
        with open(z1m, "wb") as f:
            f.truncate(1 << 20)
        p_misc = l0_after['parts']['misc']
        sess.write_bytes_and_verify(0, p_misc['start'], open(z1m, 'rb').read(), "misc 1MiB zero")
        os.remove(z1m)
        log("STEP 4 OK: metadata / userdata head / misc zeroed & verified.")

        # ---- STEP 5: Switch LUN4 GPT to State B (after all boot_b files verified!) ----
        log("STEP 5/7: Switching LUN4 GPT to slot B active ...")
        l4_ent_b = open(os.path.join(OUT, "l4_ent_b.bin"), "rb").read()
        l4_hp_b  = open(os.path.join(OUT, "l4_hp_b.bin"), "rb").read()
        l4_hb_b  = open(os.path.join(OUT, "l4_hb_b.bin"), "rb").read()
        b_ent4 = struct.unpack_from('<Q', sess.read_sectors(4, 1048575, 1), 72)[0]
        assert b_ent4 == 1048571, b_ent4
        sess.write_bytes_and_verify(4, 2, l4_ent_b, "LUN4 primary entries (B)")
        sess.write_bytes_and_verify(4, b_ent4, l4_ent_b, "LUN4 backup entries (B)")
        sess.write_bytes_and_verify(4, 1, l4_hp_b, "LUN4 primary header (B)")
        sess.write_bytes_and_verify(4, 1048575, l4_hb_b, "LUN4 backup header (B)")

        l4_now = read_gpt(sess, 4)
        act = active_slot_from_lun4(l4_now)
        assert act == '_b', f"active slot after LUN4 write is {act} != _b"
        assert l4_now['parts']['boot_b']['byte54'] == 0x7f and l4_now['parts']['boot_a']['byte54'] == 0x3a
        log(f"STEP 5 OK: LUN4 active slot = {act}, boot_b byte54=0x7f, boot_a byte54=0x3a.")

        # ---- STEP 6: Set UFS bBootLunEn = 2 and final sanity ----
        log("STEP 6/7: Setting UFS bBootLunEn = 2 ...")
        sess.set_boot_lun(2)
        # final sanity on GPT and misc after setbootablestoragedrive
        l4_chk = read_gpt(sess, 4)
        assert active_slot_from_lun4(l4_chk) == '_b'
        misc_chk = sess.read_sectors(0, p_misc['start'], 1)
        assert misc_chk == bytes(4096), "misc not zero before reset!"
        log("STEP 6 OK: bBootLunEn=2 set, GPT active=_b, misc clean.")

        # Save post-flash GPT snapshot for reference
        snap_dir = os.path.join(WORK, "after_flash_snapshot")
        os.makedirs(snap_dir, exist_ok=True)
        open(os.path.join(snap_dir, "lun0_lba0_3.bin"), "wb").write(sess.read_sectors(0, 0, 4))
        open(os.path.join(snap_dir, "lun4_lba0_5.bin"), "wb").write(sess.read_sectors(4, 0, 6))

        # ---- STEP 7: Reset into U-Boot menu ----
        log("STEP 7/7: All steps verified. Resetting into U-Boot boot menu on slot B...")
        sess.reset()
        log("Reset command sent successfully. Device should boot U-Boot on _b now.")
    finally:
        sess.close()
        logf.close()

if __name__ == '__main__':
    main()

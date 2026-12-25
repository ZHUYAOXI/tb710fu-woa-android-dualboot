import os, sys, struct, hashlib, time, json, subprocess, re

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession, file_sha256

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
BK = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"
STAGE = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage"
FB = os.path.join(WORK, "platform-tools", "fastboot.exe")
ADB = os.path.join(WORK, "platform-tools", "adb.exe")

import uuid
QCOM_INACTIVE = uuid.UUID('77036cd4-03d5-42bb-8ed1-37e5a88baa34').bytes_le


def read_gpt(sess, lun):
    h = sess.read_sectors(lun, 1, 1)
    assert h[:8] == b"EFI PART", "LUN%d GPT header bad sig %r" % (lun, h[:8])
    alt_lba, = struct.unpack_from('<Q', h, 32)
    ent_lba, = struct.unpack_from('<Q', h, 72)
    nent, esz = struct.unpack_from('<II', h, 80)
    total = (nent * esz + 4095) // 4096
    raw = sess.read_sectors(lun, ent_lba, total)
    parts = {}
    for i in range(nent):
        e = raw[i*esz:(i+1)*esz]
        if e[:16] == bytes(16):
            continue
        nm = e[56:128].decode('utf-16le', 'ignore').split('\x00')[0]
        f, l = struct.unpack_from('<QQ', e, 32)
        parts[nm] = {
            'idx': i, 'start': f, 'last': l, 'sectors': l - f + 1,
            'bytes': (l - f + 1) * 4096, 'byte54': e[54],
            'type_guid': e[:16].hex(), 'inactive': e[:16] == QCOM_INACTIVE,
        }
    return parts, {'alt_lba': alt_lba, 'ent_lba': ent_lba, 'raw': raw, 'hdr': h}


def range_digest_sha(lun_sess, lun, lba, nbytes, chunk_sectors=65536):
    assert nbytes % 4096 == 0
    total_sec = nbytes // 4096
    h = hashlib.sha256()
    done = 0
    while done < total_sec:
        cs = min(chunk_sectors, total_sec - done)
        d, raw = lun_sess.get_digest(lun, lba + done, cs)
        if d is None or len(d) != 64:
            raise RuntimeError("bad device digest at lun %d lba %d cs %d: %r" % (lun, lba + done, cs, raw))
        # device digest is sha256 of the raw sectors; to combine we must read or compute local file sha in caller
        h.update(bytes.fromhex(d))
        done += cs
    return h.hexdigest()


def device_matches_file(sess, lun, lba, path, label="", chunk_sectors=65536):
    """Compare per-chunk device sha256 with per-chunk local file sha256 (exact, no full USB readback)."""
    fsize = os.path.getsize(path)
    total_sec = fsize // 4096
    with open(path, 'rb') as f:
        done = 0
        idx = 0
        while done < total_sec:
            cs = min(chunk_sectors, total_sec - done)
            buf = f.read(cs * 4096)
            assert len(buf) == cs * 4096
            want = hashlib.sha256(buf).hexdigest()
            got, raw = sess.get_digest(lun, lba + done, cs)
            if got is None or got.lower() != want:
                print("  [%s] chunk %d mismatch (dev=%s want=%s) -> needs write" % (label, idx, got, want[:16]), flush=True)
                return False
            done += cs
            idx += 1
    return True


def ensure_file(sess, lun, lba, path, label):
    if device_matches_file(sess, lun, lba, path, label):
        print("[SKIP WRITE] %s already matches %s on device" % (label, os.path.basename(path)), flush=True)
        return True
    print("[WRITING] %s -> LUN%d LBA %d (%d bytes)" % (label, lun, lba, os.path.getsize(path)), flush=True)
    sess.write_and_verify(lun, lba, path, label=label)
    # exact byte readback for small partitions
    sz = os.path.getsize(path)
    if sz <= (32 << 20):
        back = sess.read_sectors(lun, lba, sz // 4096)
        assert back == open(path, 'rb').read(), "exact byte readback mismatch for %s" % label
        print("[BYTE VERIFY OK] %s exact %d bytes readback match" % (label, sz), flush=True)
    return True


def forensic_dumps(sess, l4, l0, tag="pre"):
    outdir = os.path.join(WORK, "forensics_" + tag)
    os.makedirs(outdir, exist_ok=True)
    info = {
        'boot_a': l4['boot_a'], 'boot_b': l4['boot_b'],
        'abl_a': l4['abl_a'], 'abl_b': l4['abl_b'],
        'vbmeta_a': l4['vbmeta_a'], 'vbmeta_b': l4['vbmeta_b'],
    }
    # local digests for quick comparison
    def sha_file(p):
        return hashlib.sha256(open(p, 'rb').read()).hexdigest()
    local = {
        'boot_a_stock': sha_file(os.path.join(BK, 'boot_a.bin')),
        'abl_a_stock': sha_file(os.path.join(BK, 'abl_a.bin')),
        'abl_cn279': sha_file(os.path.join(OUT, 'abl_b_cn279.img')),
        'vbmeta_a_stock': sha_file(os.path.join(BK, 'vbmeta_a.bin')),
        'vbmeta_a_testkey': sha_file(os.path.join(OUT, 'vbmeta_a_testkey.img')),
        'vbmeta_b_testkey': sha_file(os.path.join(OUT, 'vbmeta_b_testkey.img')),
        'boot_b_uboot': sha_file(os.path.join(OUT, 'boot_b_uboot.img')),
    }
    info['local_sha256'] = local
    print("=== FORENSICS (%s) ===" % tag, flush=True)
    for k in ('boot_a', 'boot_b', 'abl_a', 'abl_b', 'vbmeta_a', 'vbmeta_b'):
        v = l4[k]
        print("  %-9s LBA=%d byte54=0x%02x type=%s inactive=%s" % (k, v['start'], v['byte54'], v['type_guid'], v['inactive']), flush=True)
    for part in ('abl_a', 'abl_b', 'vbmeta_a', 'vbmeta_b', 'boot_a', 'boot_b'):
        p = l4[part]
        matches = []
        for k, v in l4.items():
            pass
        for lk in ('abl_a_stock', 'abl_cn279', 'vbmeta_a_stock', 'vbmeta_a_testkey', 'vbmeta_b_testkey', 'boot_a_stock', 'boot_b_uboot'):
            lp = {
                'abl_a_stock': os.path.join(BK, 'abl_a.bin'),
                'abl_cn279': os.path.join(OUT, 'abl_b_cn279.img'),
                'vbmeta_a_stock': os.path.join(BK, 'vbmeta_a.bin'),
                'vbmeta_a_testkey': os.path.join(OUT, 'vbmeta_a_testkey.img'),
                'vbmeta_b_testkey': os.path.join(OUT, 'vbmeta_b_testkey.img'),
                'boot_a_stock': os.path.join(BK, 'boot_a.bin'),
                'boot_b_uboot': os.path.join(OUT, 'boot_b_uboot.img'),
            }[lk]
            if os.path.getsize(lp) == p['bytes'] and device_matches_file(sess, 4, p['start'], lp, label="%s_vs_%s" % (part, lk)):
                matches.append(lk)
        info[part]['matches'] = matches
        print("  LIVE %-8s content matches: %s" % (part, matches), flush=True)
    # read pstoredump (32 MiB) in 4 MiB chunks
    ps_lba = l0['pstoredump']['start']
    chunks = []
    for off in range(0, 8192, 1024):
        chunks.append(sess.read_sectors(0, ps_lba + off, 1024))
    ps = b"".join(chunks)
    ps_path = os.path.join(outdir, "pstoredump_%s.bin" % tag)
    open(ps_path, 'wb').write(ps)
    strings = re.findall(rb'[\x20-\x7e]{8,}', ps)
    hits = [s.decode() for s in strings if re.search(rb'avb|vbmeta|public|key|unboot|error|fail|slot|LinuxLoader|ZUXOS|Jun ', s, re.I)]
    open(os.path.join(outdir, "pstoredump_hits.txt"), 'w').write("\n".join(hits))
    print("  pstoredump saved (%d bytes), interesting strings: %d (first 30):" % (len(ps), len(hits)), flush=True)
    for h in hits[:30]:
        print("    PSTORE:", h[:140], flush=True)
    json.dump(info, open(os.path.join(outdir, "gpt_forensics.json"), 'w'), indent=2)
    return info


def do_flash_once():
    print("Connecting Firehose (waits automatically for 9008 device)...", flush=True)
    sess = EdlSession(ack_timeout=120)
    try:
        # small sync check
        hdr0 = sess.read_sectors(0, 1, 1)
        assert hdr0[:8] == b"EFI PART", "LUN0 GPT not present on connect"
        l0, l0h = read_gpt(sess, 0)
        l4, l4h = read_gpt(sess, 4)
        assert 'w_esp' in l0 and 'windows' in l0, "LUN0 w_esp/windows GPT not present!"
        assert 'abl_a' in l4 and 'boot_b' in l4 and 'vbmeta_b' in l4, "LUN4 expected partitions missing!"

        forensic_dumps(sess, l4, l0, tag="pre")

        # 1. Flash CN279 ABL into abl_a (the one QcomBds loads for BOTH slots) and ensure abl_b too
        cn279_path = os.path.join(OUT, 'abl_b_cn279.img')
        ensure_file(sess, 4, l4['abl_a']['start'], cn279_path, "abl_a=CN279")
        ensure_file(sess, 4, l4['abl_b']['start'], cn279_path, "abl_b=CN279")

        # 2. Flash vbmeta_a = stock 23 descriptors signed with testkey; ensure vbmeta_b = testkey
        ensure_file(sess, 4, l4['vbmeta_a']['start'], os.path.join(OUT, 'vbmeta_a_testkey.img'), "vbmeta_a=testkey")
        ensure_file(sess, 4, l4['vbmeta_b']['start'], os.path.join(OUT, 'vbmeta_b_testkey.img'), "vbmeta_b=testkey")

        # 3. Ensure boot_a is stock 519 and boot_b is our U-Boot image
        ensure_file(sess, 4, l4['boot_a']['start'], os.path.join(BK, 'boot_a.bin'), "boot_a=stock519")
        ensure_file(sess, 4, l4['boot_b']['start'], os.path.join(OUT, 'boot_b_uboot.img'), "boot_b=U-Boot")

        # 4. Ensure w_esp is intact (FAT32 with Mu + slot_sw.bin)
        ensure_file(sess, 0, l0['w_esp']['start'], os.path.join(OUT, 'w_esp.raw'), "w_esp")

        # 5. Write LUN4 State B GPT (primary entries LBA2, backup entries from header, primary hdr LBA1, backup hdr alt_lba)
        l4_ent_b = open(os.path.join(OUT, 'l4_ent_b.bin'), 'rb').read()
        l4_hp_b = open(os.path.join(OUT, 'l4_hp_b.bin'), 'rb').read()
        l4_hb_b = open(os.path.join(OUT, 'l4_hb_b.bin'), 'rb').read()
        alt4 = l4h['alt_lba']
        assert alt4 == 1048575, "unexpected LUN4 alt_lba %d" % alt4
        # read backup header to get backup entries LBA dynamically
        hb4 = sess.read_sectors(4, alt4, 1)
        b_ent4 = struct.unpack_from('<Q', hb4, 72)[0]
        assert b_ent4 == 1048571, "unexpected LUN4 backup entries LBA %d" % b_ent4

        sess.write_bytes_and_verify(4, 2, l4_ent_b, "LUN4 primary entries State B")
        sess.write_bytes_and_verify(4, b_ent4, l4_ent_b, "LUN4 backup entries State B")
        sess.write_bytes_and_verify(4, 1, l4_hp_b, "LUN4 primary header State B")
        sess.write_bytes_and_verify(4, alt4, l4_hb_b, "LUN4 backup header State B")

        l4_chk, _ = read_gpt(sess, 4)
        assert l4_chk['boot_b']['byte54'] == 0x7f and l4_chk['boot_a']['byte54'] == 0x3a, (l4_chk['boot_a']['byte54'], l4_chk['boot_b']['byte54'])
        assert not l4_chk['boot_b']['inactive'] and l4_chk['boot_a']['inactive'], "LUN4 TypeGUID swap not in State B!"

        # 6. Ensure LUN0 State B GPT
        l0_ent_b = open(os.path.join(OUT, 'l0_ent_b.bin'), 'rb').read()
        l0_hp_b = open(os.path.join(OUT, 'l0_hp_b.bin'), 'rb').read()
        l0_hb_b = open(os.path.join(OUT, 'l0_hb_b.bin'), 'rb').read()
        alt0 = l0h['alt_lba']
        hb0 = sess.read_sectors(0, alt0, 1)
        b_ent0 = struct.unpack_from('<Q', hb0, 72)[0]
        if sess.read_sectors(0, 2, 1) != l0_ent_b[:4096]:
            sess.write_bytes_and_verify(0, 2, l0_ent_b, "LUN0 primary entries State B")
            sess.write_bytes_and_verify(0, b_ent0, l0_ent_b, "LUN0 backup entries State B")
            sess.write_bytes_and_verify(0, 1, l0_hp_b, "LUN0 primary header State B")
            sess.write_bytes_and_verify(0, alt0, l0_hb_b, "LUN0 backup header State B")
        else:
            print("[SKIP] LUN0 GPT already State B", flush=True)

        # 7. Zero misc (256 sectors = 1 MiB) and verify
        sess.write_bytes_and_verify(0, l0['misc']['start'], bytes(4096 * 256), "misc 1MiB zero")

        # 8. Set UFS bBootLunEn = 2 (slot B boot LUN)
        sess.set_boot_lun(2)

        print("ALL FIX WRITES VERIFIED OK -> RESETTING INTO B SLOT (CN279 abl_a -> vbmeta_b testkey -> U-Boot)...", flush=True)
        sess.reset()
        time.sleep(2)
    finally:
        sess.close()


def post_boot_watch(seconds=300):
    print("Starting post-boot USB/serial watcher for %d seconds..." % seconds, flush=True)
    try:
        import serial
        import serial.tools.list_ports
        has_serial = True
    except Exception as e:
        print("pyserial unavailable:", e, flush=True)
        has_serial = False

    known_coms = set()
    if has_serial:
        known_coms = {p.device for p in serial.tools.list_ports.comports()}

    log_path = os.path.join(WORK, "uboot_fix_serial.log")
    ser = None
    cur_port = None
    t0 = time.time()
    last_dev_check = 0
    while time.time() - t0 < seconds:
        el = time.time() - t0
        # open newly appeared COM port
        if has_serial and ser is None:
            coms = {p.device: p for p in serial.tools.list_ports.comports()}
            new_coms = [d for d in coms if d not in known_coms]
            # also try any USB serial port if none known
            if not new_coms:
                for d, p in coms.items():
                    if 'USB' in (p.description or '').upper() or (p.vid is not None):
                        new_coms = [d]
                        break
            for d in new_coms:
                try:
                    ser = serial.Serial(d, 115200, timeout=0.2, write_timeout=1)
                    cur_port = d
                    print("[SERIAL] Opened %s (%s) at t=%.1fs" % (d, coms[d].description, el), flush=True)
                    break
                except Exception as e:
                    print("[SERIAL] failed to open %s: %s" % (d, e), flush=True)

        if ser is not None:
            try:
                data = ser.read(4096)
                if data:
                    with open(log_path, 'ab') as f:
                        f.write(data)
                    txt = data.decode('utf-8', 'replace')
                    print("[UART %s] %s" % (cur_port, txt.rstrip()), flush=True)
            except Exception as e:
                print("[SERIAL] read error/disconnect on %s: %s" % (cur_port, e), flush=True)
                try:
                    ser.close()
                except Exception:
                    pass
                ser = None
                known_coms.add(cur_port)

        if time.time() - last_dev_check >= 15:
            last_dev_check = time.time()
            fb_out = ""
            ad_out = ""
            try:
                r = subprocess.run([FB, "devices"], capture_output=True, text=True, timeout=6)
                fb_out = r.stdout.strip().replace('\n', ' | ')
            except Exception as e:
                fb_out = "err %s" % e
            try:
                r = subprocess.run([ADB, "devices"], capture_output=True, text=True, timeout=6)
                ad_out = r.stdout.strip().splitlines()[1:] if r.stdout else []
                ad_out = " | ".join(x for x in ad_out if x.strip())
            except Exception as e:
                ad_out = "err %s" % e
            print("[DEVICES t=%.0fs] fastboot=[%s] adb=[%s]" % (el, fb_out, ad_out), flush=True)

        time.sleep(1)

    if ser is not None:
        try:
            ser.close()
        except Exception:
            pass
    print("Post-boot watcher finished. Serial log at %s" % log_path, flush=True)


def main():
    attempt = 0
    while attempt < 5:
        attempt += 1
        try:
            do_flash_once()
            break
        except Exception as e:
            import traceback
            print("[ATTEMPT %d FAILED] %r" % (attempt, e), flush=True)
            traceback.print_exc()
            time.sleep(6)
            print("Retrying (reconnecting to 9008)...", flush=True)
    else:
        print("ALL 5 ATTEMPTS FAILED - leaving device in 9008 without reset", flush=True)
        sys.exit(1)
    post_boot_watch(300)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Flash slotarm v2: pstoredump blobs + modified odm (3 extents) + vbmeta_slotarm2 -> reset."""
import hashlib
import os
import sys
import time
import traceback

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

KIT = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64'
WORK = r'D:\shuaji\_work\slotarm'
ODM = r'D:\shuaji\_work\odm'
TMP = r'D:\shuaji\mac-iso\adapt\tmp'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main():
    sys.path.insert(0, os.path.join(KIT, 'kit'))
    import app  # noqa: E402
    app.setup()
    from tb import sources  # noqa: E402

    log = os.path.join(app.WORK, 'device', 'edl-slotarm2-flash-%s.log' % time.strftime('%H%M%S'))
    src = sources.EdlSource(sources.find_loader(), log)
    print('sahara:', bool(src.sahara.get('chip_serial')), 'slot:', src.slot, flush=True)

    # --- 1) pstoredump blobs (front at +0, back at +34 sectors) ---
    pd = src.parts['pstoredump']
    print('pstoredump', pd, flush=True)
    front = open(os.path.join(WORK, 'slotarm_blob_front.bin'), 'rb').read()
    back = open(os.path.join(WORK, 'slotarm_blob_back.bin'), 'rb').read()
    assert len(front) == 139264 and len(back) == 139264
    src.edl('ws', pd['start'], os.path.join(WORK, 'slotarm_blob_front.bin'), '--lun=%d' % pd['lun'])
    src.edl('ws', pd['start'] + 34, os.path.join(WORK, 'slotarm_blob_back.bin'), '--lun=%d' % pd['lun'])
    rb = os.path.join(OUT_TMP := TMP, 'slotarm2_pd_rb.bin')
    src.read_sectors(pd['lun'], pd['start'], 68, rb)
    got = open(rb, 'rb').read()
    print('pstoredump readback', len(got), got == front + back, flush=True)
    if got != front + back:
        raise SystemExit('pstoredump readback mismatch')

    # --- 2) odm 3 extents ---
    sp = src.parts['super']; print('super', sp, flush=True)
    odm = open(os.path.join(ODM, 'odm_mod_data.img'), 'rb').read()
    ext = [(3032, 2048), (48, 29616304), (16, 34380960)]
    pos = 0
    for ns, td in ext:
        n = ns * 512
        chunk = odm[pos:pos + n]; pos += n
        lba = sp['start'] + (td * 512) // 4096
        tf = os.path.join(TMP, 'odm2_ext_%d.bin' % (td // 8))
        open(tf, 'wb').write(chunk)
        print('odm extent', ns, 'target_data', td, 'lba', lba, 'len', len(chunk), flush=True)
        src.edl('ws', lba, tf, '--lun=%d' % sp['lun'])
        rb2 = os.path.join(TMP, 'odm2_ext_rb.bin')
        src.read_sectors(sp['lun'], lba, n // 4096, rb2)
        if open(rb2, 'rb').read() != chunk:
            raise SystemExit('odm extent readback mismatch')
    print('odm written + verified total', pos, flush=True)

    # --- 3) vbmeta_a -> vbmeta_slotarm2.img ---
    vb = src.parts['vbmeta_a']
    vf = os.path.join(WORK, 'vbmeta_slotarm2.img')
    d = open(vf, 'rb').read()
    if len(d) != vb['bytes']:
        raise SystemExit('vbmeta size mismatch %d' % len(d))
    src.edl('ws', vb['start'], vf, '--lun=%d' % vb['lun'])
    rb3 = os.path.join(TMP, 'slotarm2_vb_rb.bin')
    src.read_sectors(vb['lun'], vb['start'], vb['bytes'] // 4096, rb3)
    if open(rb3, 'rb').read() != d:
        raise SystemExit('vbmeta readback mismatch')
    print('vbmeta readback OK', sha(d)[:16], flush=True)

    print('\nALL OK -> reset', flush=True)
    src.reset()
    print('reset sent', flush=True)


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        print('[FAILED] left in 9008', flush=True)
        sys.exit(1)

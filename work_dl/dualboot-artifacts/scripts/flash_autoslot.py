#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Flash odm_autoslot (3 extents) + vbmeta_autoslot via EDL, then reset."""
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
ODM = r'D:\shuaji\_work\odm'
TMP = r'D:\shuaji\mac-iso\adapt\tmp'


def main():
    sys.path.insert(0, os.path.join(KIT, 'kit'))
    import app  # noqa
    app.setup()
    from tb import sources  # noqa

    log = os.path.join(app.WORK, 'device', 'edl-autoslot-flash-%s.log' % time.strftime('%H%M%S'))
    src = sources.EdlSource(sources.find_loader(), log)
    print('sahara:', bool(src.sahara.get('chip_serial')), 'slot:', src.slot, flush=True)

    odm = open(os.path.join(ODM, 'odm_autoslot_data.img'), 'rb').read()
    print('odm data size', len(odm), flush=True)
    assert len(odm) == 1585152
    sp = src.parts['super']; print('super', sp, flush=True)

    ext = [(3032, 2048), (48, 29616304), (16, 34380960)]
    pos = 0
    for ns, td in ext:
        n = ns * 512
        chunk = odm[pos:pos + n]; pos += n
        lba = sp['start'] + (td * 512) // 4096
        tf = os.path.join(TMP, 'odm_as_ext_%d.bin' % td)
        open(tf, 'wb').write(chunk)
        print('odm extent', ns, td, 'lba', lba, 'len', len(chunk), flush=True)
        src.edl('ws', lba, tf, '--lun=%d' % sp['lun'])
        rb2 = os.path.join(TMP, 'odm_as_ext_rb.bin')
        src.read_sectors(sp['lun'], lba, n // 4096, rb2)
        if open(rb2, 'rb').read() != chunk:
            raise SystemExit('odm extent readback mismatch')
    print('odm written', pos, flush=True)

    vb = src.parts['vbmeta_a']
    vf = os.path.join(ODM, 'vbmeta_autoslot.img')
    dd = open(vf, 'rb').read()
    assert len(dd) == vb['bytes']
    src.edl('ws', vb['start'], vf, '--lun=%d' % vb['lun'])
    rb3 = os.path.join(TMP, 'autoslot_vb_rb.bin')
    src.read_sectors(vb['lun'], vb['start'], vb['bytes'] // 4096, rb3)
    if open(rb3, 'rb').read() != dd:
        raise SystemExit('vbmeta readback mismatch')
    print('vbmeta readback OK', hashlib.sha256(dd).hexdigest()[:16], flush=True)
    print('reset ...', flush=True)
    src.reset()
    print('reset sent', flush=True)


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        print('[FAILED]', flush=True)
        sys.exit(1)

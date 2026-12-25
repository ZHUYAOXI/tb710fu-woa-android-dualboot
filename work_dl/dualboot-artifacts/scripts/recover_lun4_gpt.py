#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Recover LUN4 GPT from baseline snapshot, restore stock odm and init_boot-only vbmeta."""
import os
import sys
import time
import traceback

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

KIT = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64'
TMP = r'D:\shuaji\mac-iso\adapt\tmp'
WORK = r'D:\shuaji\_work\slotarm'
ODM = r'D:\shuaji\_work\odm'
ODM_OFFSETS = [9864, 3711646, 4307228]
ODM_LENGTHS = [1552384, 24576, 8192]
VBMETA_A_START = 479082
SDE_TOTAL = 1048576


def main():
    sys.path.insert(0, os.path.join(KIT, 'kit'))
    import app  # noqa: E402
    app.setup()
    from tb import sources, layout  # noqa: E402

    log = os.path.join(app.WORK, 'device', 'edl-recover-%s.log' % time.strftime('%H%M%S'))
    src = sources.EdlSource(sources.find_loader(), log)
    print('sahara:', bool(src.sahara.get('chip_serial')), flush=True)

    # 1) LUN4 GPT baseline front/back
    fp = os.path.join(WORK, 'before_flash_lun4_front.bin')
    bp = os.path.join(WORK, 'before_flash_lun4_back.bin')
    src.edl('ws', 0, fp, '--lun=4')
    src.edl('ws', SDE_TOTAL - 34, bp, '--lun=4')
    f = os.path.join(TMP, 'recover_front_rb.bin'); b = os.path.join(TMP, 'recover_back_rb.bin')
    src.read_sectors(4, 0, 34, f); src.read_sectors(4, SDE_TOTAL - 34, 34, b)
    print('GPT front match', open(f, 'rb').read() == open(fp, 'rb').read(), flush=True)
    print('GPT back match', open(b, 'rb').read() == open(bp, 'rb').read(), flush=True)

    # 2) restore odm original (3 extents)
    odm = open(os.path.join(ODM, 'odm_orig.img'), 'rb').read()
    assert len(odm) == 1585152
    pos = 0
    for lba, n in zip(ODM_OFFSETS, ODM_LENGTHS):
        tf = os.path.join(TMP, 'recover_odm_%d.bin' % lba)
        open(tf, 'wb').write(odm[pos:pos + n]); pos += n
        src.edl('ws', lba, tf, '--lun=0')
        print('odm ext written', lba, n, flush=True)

    # 3) vbmeta a: init_boot-only rebuild (stock odm desc) -> vbmeta_slotarm.img
    vf = os.path.join(WORK, 'vbmeta_slotarm.img')
    d = open(vf, 'rb').read()
    src.edl('ws', VBMETA_A_START, vf, '--lun=4')
    print('vbmeta written', len(d), flush=True)

    # verify via printgpt after restore
    out = src.edl('printgpt')
    src.parts = layout.parse_printgpt(out); src.names_count = layout.printgpt_name_counts(out)
    print('after restore: nparts', len(src.parts), 'slot', src.slot, flush=True)
    print('boot_a', layout.ab_state(src.parts.get('boot_a', {}).get('flags', 0)), flush=True)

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
        print('[FAILED] left in 9008', flush=True)
        sys.exit(1)

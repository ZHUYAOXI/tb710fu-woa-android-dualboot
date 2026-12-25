#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Swap the A/B partition NAMES on LUN4 and LUN0 so that the current B-slot Android becomes slot A.

State before: after UEFI menu 'android' switch -> B active, Android in B, mac UEFI in A.
After: names swapped -> Android is *_a (A active), mac UEFI is *_b.
Then boot LUN1 and reset -> test whether Android boots 'as slot A'.
"""
import os
import sys
import time
import traceback

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

KIT = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64'
MACROOT = r'D:\shuaji\mac-iso\adapt'
TMP = os.path.join(MACROOT, 'tmp')


def name_of(raw):
    return raw[56:128].decode('utf-16le').split('\0')[0]


def set_name(ents, i, esz, newname):
    b = newname.encode('utf-16le')
    if len(b) > 72:
        raise SystemExit('name too long ' + newname)
    ents[i * esz + 56:i * esz + 128] = b + bytes(72 - len(b))


def main():
    sys.path.insert(0, os.path.join(KIT, 'kit'))
    import app  # noqa: E402
    app.setup()
    from tb import sources, layout  # noqa: E402
    sys.path.insert(0, r'D:\shuaji\_tools')
    import mac_adapt_flash as maf  # noqa: E402

    log = os.path.join(app.WORK, 'device', 'edl-swapnames-%s.log' % time.strftime('%H%M%S'))
    src = sources.EdlSource(sources.find_loader(), log)
    print('sahara:', bool(src.sahara.get('chip_serial')), 'slot:', src.slot, flush=True)
    print('boot_a:', layout.ab_state(src.parts['boot_a']['flags']), 'boot_b:', layout.ab_state(src.parts['boot_b']['flags']), flush=True)

    # ---- LUN4 ----
    total4 = src.luns[4]
    pf = os.path.join(TMP, 'lun4f_swapnames.bin'); pb = os.path.join(TMP, 'lun4b_swapnames.bin')
    src.read_sectors(4, 0, 34, pf); src.read_sectors(4, total4 - 34, 34, pb)
    front = bytearray(open(pf, 'rb').read()); back = bytearray(open(pb, 'rb').read())
    hf, hsf, elf, nf, eszf, eofff, ef = maf.hdr_info(bytes(front), 0)
    hb, hsb, elb, nb, eszb, eoffb, eb = maf.hdr_info(bytes(back), total4 - 34)
    ents = bytearray(ef)
    changed = 0
    for i in range(nf):
        nm = name_of(ents[i * eszf:(i + 1) * eszf])
        if nm.endswith('_a'):
            set_name(ents, i, eszf, nm[:-1] + 'b'); changed += 1
        elif nm.endswith('_b'):
            set_name(ents, i, eszf, nm[:-1] + 'a'); changed += 1
    print('LUN4 names swapped:', changed, flush=True)
    maf.store_ents(front, hf, hsf, eofff, bytes(ents)); maf.store_ents(back, hb, hsb, eoffb, bytes(ents))
    maf.write_blob(src, 4, elf, bytes(ents), 'swapnames4_front_entries')
    maf.write_blob(src, 4, 1, bytes(front[4096:8192]), 'swapnames4_front_header')
    maf.write_blob(src, 4, elb, bytes(ents), 'swapnames4_back_entries')
    maf.write_blob(src, 4, total4 - 1, bytes(back[-4096:]), 'swapnames4_back_header')

    # ---- LUN0 (only vbmeta_system_a/b) ----
    total0 = 61390848
    pf0 = os.path.join(TMP, 'lun0f_swapnames.bin'); pb0 = os.path.join(TMP, 'lun0b_swapnames.bin')
    src.read_sectors(0, 0, 34, pf0); src.read_sectors(0, total0 - 34, 34, pb0)
    f0 = bytearray(open(pf0, 'rb').read()); b0 = bytearray(open(pb0, 'rb').read())
    hf0, hsf0, elf0, nf0, eszf0, eofff0, ef0 = maf.hdr_info(bytes(f0), 0)
    hb0, hsb0, elb0, nb0, eszb0, eoffb0, eb0 = maf.hdr_info(bytes(b0), total0 - 34)
    e0 = bytearray(ef0); ch0 = 0
    for i in range(nf0):
        nm = name_of(e0[i * eszf0:(i + 1) * eszf0])
        if nm.endswith('_a'):
            set_name(e0, i, eszf0, nm[:-1] + 'b'); ch0 += 1
        elif nm.endswith('_b'):
            set_name(e0, i, eszf0, nm[:-1] + 'a'); ch0 += 1
    print('LUN0 names swapped:', ch0, flush=True)
    if ch0:
        maf.store_ents(f0, hf0, hsf0, eofff0, bytes(e0)); maf.store_ents(b0, hb0, hsb0, eoffb0, bytes(e0))
        maf.write_blob(src, 0, elf0, bytes(e0), 'swapnames0_front_entries')
        maf.write_blob(src, 0, 1, bytes(f0[4096:8192]), 'swapnames0_front_header')
        maf.write_blob(src, 0, elb0, bytes(e0), 'swapnames0_back_entries')
        maf.write_blob(src, 0, total0 - 1, bytes(b0[-4096:]), 'swapnames0_back_header')

    out = src.edl('printgpt', ok=r'Parsing Lun 0')
    src.parts = layout.parse_printgpt(out); src.names_count = layout.printgpt_name_counts(out)
    print('after name swap:', layout.active_slot(src.parts), 'slot', src.slot,
          'boot_a', layout.ab_state(src.parts['boot_a']['flags']), 'boot_b', layout.ab_state(src.parts['boot_b']['flags']), flush=True)
    # sanity: boot_a head should be ANDROID! now
    chk = os.path.join(TMP, 'swapnames_boota_head.bin')
    src.read_sectors(4, src.parts['boot_a']['start'], 1, chk)
    print('boot_a first 16:', open(chk, 'rb').read(16).hex(), flush=True)

    if layout.active_slot(src.parts) != '_a':
        raise SystemExit('after name swap active slot is not _a')

    print('set boot LUN 1 ...', flush=True)
    src.edl('setbootablestoragedrive', '1')

    print('zero misc ...', flush=True)
    m = src.parts['misc']; z = os.path.join(TMP, 'misc_zero_swapnames.bin')
    open(z, 'wb').write(bytes(m['bytes']))
    src.edl('ws', m['start'], z, '--lun=%d' % m['lun'])
    print('reset to Android-as-slot-A ...', flush=True)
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

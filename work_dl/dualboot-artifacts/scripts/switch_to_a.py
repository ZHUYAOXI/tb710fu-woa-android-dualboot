#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Switch active slot back to A (UEFI menu) from EDL 9008 after the Android bootloop."""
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


def main():
    sys.path.insert(0, os.path.join(KIT, 'kit'))
    import app  # noqa: E402
    app.setup()
    from tb import sources, layout  # noqa: E402
    sys.path.insert(0, r'D:\shuaji\_tools')
    import mac_adapt_flash as maf  # noqa: E402

    log = os.path.join(app.WORK, 'device', 'edl-switchtoa-%s.log' % time.strftime('%H%M%S'))
    src = sources.EdlSource(sources.find_loader(), log)
    print('sahara:', bool(src.sahara.get('chip_serial')), 'slot:', src.slot, flush=True)
    print('boot_a:', layout.ab_state(src.parts['boot_a']['flags']), 'boot_b:', layout.ab_state(src.parts['boot_b']['flags']), flush=True)

    total4 = src.luns[4]
    pf = os.path.join(TMP, 'lun4f_switcha.bin'); pb = os.path.join(TMP, 'lun4b_switcha.bin')
    src.read_sectors(4, 0, 34, pf); src.read_sectors(4, total4 - 34, 34, pb)
    front = bytearray(open(pf, 'rb').read()); back = bytearray(open(pb, 'rb').read())
    hf, hsf, elf, nf, eszf, eofff, ef = maf.hdr_info(bytes(front), 0)
    hb, hsb, elb, nb, eszb, eoffb, eb = maf.hdr_info(bytes(back), total4 - 34)
    if ef != eb:
        raise SystemExit('front/back entries differ')
    ents = bytearray(ef); names = maf.names_of(ents, nf, eszf)
    ia = names['boot_a']; ib = names['boot_b']
    need_swap = bytes(ents[ia * eszf:ia * eszf + 16]) == maf.QCOM_INACTIVE
    print('need_guid_swap_for_A:', need_swap, flush=True)
    cnt = 0
    for nm, ia_ in names.items():
        if not nm.endswith('_a'):
            continue
        base = nm[:-2]; ib_ = names.get(base + '_b')
        if ib_ is None:
            continue
        if need_swap:
            ta = bytes(ents[ia_ * eszf:ia_ * eszf + 16]); tb = bytes(ents[ib_ * eszf:ib_ * eszf + 16])
            if ta != tb:
                ents[ia_ * eszf:ia_ * eszf + 16] = tb; ents[ib_ * eszf:ib_ * eszf + 16] = ta
        va, vb = (0x7F, 0x3A) if base == 'boot' else (0x04, 0x00)
        if ents[ia_ * eszf + 54] != va:
            ents[ia_ * eszf + 54] = va; cnt += 1
        if ents[ib_ * eszf + 54] != vb:
            ents[ib_ * eszf + 54] = vb; cnt += 1
    print('attributes changed:', cnt, flush=True)
    print('boot_a now:', layout.ab_state(int.from_bytes(ents[ia * eszf + 48:ia * eszf + 56], 'little')),
          'boot_b now:', layout.ab_state(int.from_bytes(ents[ib * eszf + 48:ib * eszf + 56], 'little')), flush=True)
    maf.store_ents(front, hf, hsf, eofff, bytes(ents))
    maf.store_ents(back, hb, hsb, eoffb, bytes(ents))
    maf.write_blob(src, 4, elf, bytes(ents), 'switcha_front_entries')
    maf.write_blob(src, 4, 1, bytes(front[4096:8192]), 'switcha_front_header')
    maf.write_blob(src, 4, elb, bytes(ents), 'switcha_back_entries')
    maf.write_blob(src, 4, total4 - 1, bytes(back[-4096:]), 'switcha_back_header')
    out = src.edl('printgpt', ok=r'Parsing Lun 0')
    src.parts = layout.parse_printgpt(out); src.names_count = layout.printgpt_name_counts(out)
    print('after GPT: active=%s boot_a=%s' % (layout.active_slot(src.parts), layout.ab_state(src.parts['boot_a']['flags'])), flush=True)
    if layout.active_slot(src.parts) != '_a':
        raise SystemExit('active is not _a')

    print('\nset boot LUN 1 ...', flush=True)
    src.edl('setbootablestoragedrive', '1')

    print('\nzero misc ...', flush=True)
    m = src.parts['misc']; z = os.path.join(TMP, 'misc_zero_switcha.bin')
    open(z, 'wb').write(bytes(m['bytes']))
    src.edl('ws', m['start'], z, '--lun=%d' % m['lun'])
    rbm = os.path.join(TMP, 'misc_zero_switcha.rb.bin')
    src.read_sectors(m['lun'], m['start'], m['bytes'] // 4096, rbm)
    if open(rbm, 'rb').read() != bytes(m['bytes']):
        raise SystemExit('misc readback mismatch')

    print('\nALL OK -> reset to A / UEFI menu', flush=True)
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

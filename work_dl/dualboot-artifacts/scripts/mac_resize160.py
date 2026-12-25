#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resize the macOS unixnu partition from 64 GiB to 160 GiB (destroys macOS Data).

- LUN0 GPT: shrink userdata, set unixnu start=end_excl-41943040, sectors=41943040
- write the new unixnu root image (17.6 GB) at the new start, meta.bin at start+offset
- write build160 vendor_boot_a + vbmeta_a (160GiB Data seed, testkey full-A vbmeta)
- boot_a attr should already be successful; just print it
- clear misc, reset
"""
import hashlib
import json
import os
import struct
import sys
import time
import traceback

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

KIT = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64'
MACROOT = r'D:\shuaji\mac-iso\adapt'
B160 = os.path.join(MACROOT, 'build160')
ROOT_RAW = os.path.join(MACROOT, 'build64', 'unixnu_root.raw')
TMP = os.path.join(MACROOT, 'tmp')
PRE = os.path.join(MACROOT, 'pre160')


def sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(1 << 24)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def main():
    sys.path.insert(0, os.path.join(KIT, 'kit'))
    import app  # noqa: E402
    app.setup()
    from tb import sources, layout, flash  # noqa: E402
    sys.path.insert(0, r'D:\shuaji\_tools')
    import mac_adapt_flash as maf  # noqa: E402

    os.makedirs(TMP, exist_ok=True)
    os.makedirs(PRE, exist_ok=True)
    info = json.load(open(os.path.join(B160, 'build.json'), encoding='utf-8'))
    print('build160: gib=%s offset=%s pages=%s meta=%s' % (
        info['gib'], info['offset'], info['pages'], info['files']['meta.bin']['bytes']), flush=True)

    log = os.path.join(app.WORK, 'device', 'edl-resize160-%s.log' % time.strftime('%H%M%S'))
    src = sources.EdlSource(sources.find_loader(), log)
    print('sahara:', bool(src.sahara.get('chip_serial')), 'slot:', src.slot, flush=True)
    ba = layout.ab_state(src.parts['boot_a']['flags'])
    print('boot_a:', ba, flush=True)
    if src.slot != '_a':
        raise SystemExit('slot is not _a')
    if 'unixnu' not in src.parts:
        raise SystemExit('no unixnu partition')

    # ---- read + snapshot LUN0 GPT ----
    head = src.read_sectors  # noqa: F841
    fp = os.path.join(PRE, 'front.bin'); bp = os.path.join(PRE, 'back.bin')
    src.read_sectors(0, 0, 34, fp)
    front = bytearray(open(fp, 'rb').read())
    hf, hsf, elf, nf, eszf, eofff, ef = maf.hdr_info(bytes(front), 0)
    alt = struct.unpack_from('<Q', front, hf + 32)[0]
    total0 = alt + 1
    print('total0 from GPT alternate+1 =', total0, 'entries', nf, eszf, 'first_entry_lba', elf, flush=True)
    src.read_sectors(0, total0 - 34, 34, bp)
    back = bytearray(open(bp, 'rb').read())
    hb, hsb, elb, nb, eszb, eoffb, eb = maf.hdr_info(bytes(back), total0 - 34)
    if eszf != eszb or nf != nb or ef != eb:
        raise SystemExit('front/back GPT mismatch')
    ents = bytearray(ef)
    nm = maf.names_of(ents, nf, eszf)
    print('names:', [k for k in nm if k in ('userdata', 'unixnu')], 'n=', len(nm), flush=True)
    if 'userdata' not in nm or 'unixnu' not in nm:
        raise SystemExit('missing userdata/unixnu name')
    iu = nm['unixnu']; iud = nm['userdata']
    def getpart(i, esz=eszf):
        start, end = struct.unpack_from('<QQ', ents, i * esz + 32)
        return start, end - start + 1
    ud_start, ud_sectors = getpart(iud)
    un_start, un_sectors = getpart(iu)
    print('BEFORE userdata %d..%d (%d)  unixnu %d..%d (%d)' % (
        ud_start, ud_start + ud_sectors - 1, ud_sectors, un_start, un_start + un_sectors - 1, un_sectors), flush=True)
    old_un_end = un_start + un_sectors
    want = 160 * (1 << 30) // 4096
    new_un_start = old_un_end - want
    if new_un_start <= ud_start:
        raise SystemExit('not enough userdata to shrink')
    new_ud_sectors = new_un_start - ud_start
    print('NEW unixnu start=%d sectors=%d (%.1f GiB), userdata sectors=%d' % (
        new_un_start, want, want * 4096 / (1 << 30), new_ud_sectors), flush=True)

    # snapshot bookkeeping
    json.dump({'total0': total0, 'userdata': [ud_start, ud_sectors], 'unixnu': [un_start, un_sectors],
               'new_unixnu': [new_un_start, want]},
              open(os.path.join(PRE, 'snapshot.json'), 'w'))

    # edit entries
    struct.pack_into('<Q', ents, iud * eszf + 40, ud_start + new_ud_sectors - 1)  # ending LBA
    struct.pack_into('<Q', ents, iu * eszf + 32, new_un_start)
    struct.pack_into('<Q', ents, iu * eszf + 40, new_un_start + want - 1)
    maf.store_ents(front, hf, hsf, eofff, bytes(ents))
    maf.store_ents(back, hb, hsb, eoffb, bytes(ents))

    print('\n[1] write LUN0 GPT (start %d, size %d sectors = 160GiB) ...' % (new_un_start, want), flush=True)
    maf.write_blob(src, 0, elf, bytes(ents), 'r160_front_entries')
    maf.write_blob(src, 0, 1, bytes(front[4096:8192]), 'r160_front_header')
    maf.write_blob(src, 0, elb, bytes(ents), 'r160_back_entries')
    maf.write_blob(src, 0, total0 - 1, bytes(back[-4096:]), 'r160_back_header')
    out = src.edl('printgpt', ok=r'Parsing Lun 0')
    src.parts = layout.parse_printgpt(out); src.names_count = layout.printgpt_name_counts(out)
    u = src.parts['unixnu']; ud = src.parts['userdata']
    print('after GPT: unixnu', u['start'], u['sectors'], 'userdata', ud['start'], ud['sectors'], flush=True)
    if u['start'] != new_un_start or u['sectors'] != want:
        raise SystemExit('GPT readback mismatch: %s' % (u,))
    if ud['start'] + ud['sectors'] != new_un_start:
        raise SystemExit('userdata end mismatch')
    try:
        print('active_slot after LUN0 edit:', layout.active_slot(src.parts), flush=True)
    except Exception as ex:
        print('active_slot error', ex, flush=True)

    # ---- write root image + metadata ----
    print('\n[2] write new unixnu root at %d ...' % new_un_start, flush=True)
    maf.write_blob(src, 0, new_un_start, bytes(4096), 'r160_head_zero')
    maf.write_blob(src, 0, new_un_start + info['offset'], bytes(4096), 'r160_meta_zero')

    t0 = time.time()
    src.edl('ws', new_un_start, ROOT_RAW, '--lun=0')
    print('root write %.1f min' % ((time.time() - t0) / 60), flush=True)
    rbp = os.path.join(TMP, 'r160_root_rb.bin')
    src.read_sectors(0, new_un_start, info['root_bytes'] // 4096, rbp)
    got = sha_file(rbp)
    print('root readback sha', got, flush=True)
    if got != info['root_sha256']:
        raise SystemExit('root readback sha mismatch')
    print('root OK; write meta ...', flush=True)
    metap = os.path.join(B160, 'meta.bin')
    src.edl('ws', new_un_start + info['offset'], metap, '--lun=0')
    mlen = os.path.getsize(metap)
    rbm = os.path.join(TMP, 'r160_meta_rb.bin')
    src.read_sectors(0, new_un_start + info['offset'], mlen // 4096, rbm)
    if sha_file(rbm) != sha_file(metap):
        raise SystemExit('meta readback mismatch')
    print('meta readback OK (%d bytes)' % mlen, flush=True)

    # ---- write build160 vendor_boot_a + vbmeta_a ----
    print('\n[3] write vendor_boot_a + vbmeta_a (build160) ...', flush=True)
    w = flash.Writer(src, TMP)
    for name, fn in (('vendor_boot_a', 'vendor_boot.img'), ('vbmeta_a', 'vbmeta.img')):
        p = os.path.join(B160, fn); d = open(p, 'rb').read()
        print('  ', name, len(d), hashlib.sha256(d).hexdigest()[:16], flush=True)
        w.write_file(name, p, {'bytes': len(d), 'sha256': hashlib.sha256(d).hexdigest()})

    ba2 = layout.ab_state(src.parts['boot_a']['flags'])
    print('boot_a state:', ba2, flush=True)
    if not ba2.get('successful'):
        print('WARNING: boot_a successful is not set', flush=True)

    # ---- misc zero ----
    print('\n[4] zero misc ...', flush=True)
    m = src.parts['misc']; z = os.path.join(TMP, 'misc_zero_r160.bin')
    open(z, 'wb').write(bytes(m['bytes']))
    src.edl('ws', m['start'], z, '--lun=%d' % m['lun'])
    rbmisc = os.path.join(TMP, 'misc_zero_r160.rb.bin')
    src.read_sectors(m['lun'], m['start'], m['bytes'] // 4096, rbmisc)
    if open(rbmisc, 'rb').read() != bytes(m['bytes']):
        raise SystemExit('misc readback mismatch')

    print('\nALL OK -> reset (first boot of 160GiB Data seed may take minutes)', flush=True)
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


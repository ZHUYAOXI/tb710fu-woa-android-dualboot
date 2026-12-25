#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild Android init_boot ramdisk with slotarm init service + blobs, and verify hashes."""
import hashlib
import os
import subprocess
import sys

WORK = r'D:\shuaji\_work\initboot_stock'
OUT = r'D:\shuaji\_work\slotarm'
MK = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\tools\mkbootimg\mkbootimg.py'
CY = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\runtime\windows-x64\cygwin\bin'
LZ4 = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\runtime\windows-x64\cygwin\usr\local\bin\lz4.exe'
PY = sys.executable


def parse_cpio(d):
    ents = []
    i = 0
    while i + 110 <= len(d):
        if d[i:i+6] not in (b'070701', b'070702'):
            raise SystemExit('bad cpio magic at %d: %r' % (i, d[i:i+8]))
        hdr = d[i:i+110]
        f = [int(hdr[6 + j*8:6 + (j+1)*8], 16) for j in range(13)]
        (ino, mode, uid, gid, nlink, mtime, filesize,
         devmajor, devminor, rdevmajor, rdevminor, namesize, chk) = f
        name = d[i+110:i+110+namesize-1].decode('utf-8')
        i += 110 + namesize
        i = (i + 3) & ~3
        data = d[i:i+filesize]
        i += filesize
        i = (i + 3) & ~3
        if name == 'TRAILER!!!':
            break
        ents.append(dict(ino=ino, mode=mode, uid=uid, gid=gid, nlink=nlink, mtime=mtime,
                         data=data, devmajor=devmajor, devminor=devminor,
                         rdevmajor=rdevmajor, rdevminor=rdevminor, name=name))
    return ents


def build_cpio(ents):
    out = bytearray()
    for e in ents:
        name = e['name'].encode() + b'\0'
        hdr = ('070701'
               + ''.join('%08x' % v for v in (
                   e['ino'], e['mode'], e['uid'], e['gid'], e['nlink'], e['mtime'],
                   len(e['data']), e['devmajor'], e['devminor'], e['rdevmajor'], e['rdevminor'],
                   len(name), 0)))
        out += hdr.encode()
        out += name
        out += b'\0' * ((-len(out)) % 4)
        out += e['data']
        out += b'\0' * ((-len(out)) % 4)
    out += b'070701' + b''.join(b'%08x' % v for v in (0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0)) + b'TRAILER!!!\0'
    out += b'\0' * ((-len(out)) % 4)
    return bytes(out)


def main():
    raw = open(os.path.join(WORK, 'ramdisk.raw'), 'rb').read()
    ents = parse_cpio(raw)
    print('stock entries', len(ents), 'rawlen', len(raw))
    names = {e['name'] for e in ents}

    newfiles = [
        ('system/etc/init/slotarm.rc', os.path.join(OUT, 'slotarm.rc'), 0o100644),
        ('slotarm_bin', os.path.join(OUT, 'slotarm_bin'), 0o100755),
    ]
    ino = max(e['ino'] for e in ents) + 1
    mtime = max(e['mtime'] for e in ents)
    for nm, path, mode in newfiles:
        if nm in names:
            raise SystemExit('already exists: ' + nm)
        data = open(path, 'rb').read()
        ents.append(dict(ino=ino, mode=mode, uid=0, gid=0, nlink=1, mtime=mtime,
                         data=data, devmajor=0, devminor=0, rdevmajor=0, rdevminor=0, name=nm))
        ino += 1
        print('add', nm, len(data), oct(mode))

    newraw = build_cpio(ents)
    open(os.path.join(OUT, 'ramdisk_new.raw'), 'wb').write(newraw)
    print('new raw', len(newraw))
    # verify round-trip
    ents2 = parse_cpio(newraw)
    assert len(ents2) == len(ents) and [e['name'] for e in ents2] == [e['name'] for e in ents]
    print('cpio roundtrip OK')

    # lz4 legacy compress
    env = dict(os.environ)
    env['PATH'] = CY + ';' + env.get('PATH', '')
    dst = os.path.join(OUT, 'ramdisk_new.lz4')
    r = subprocess.run([LZ4, '-f', '-l', '-12', '--favor-decSpeed', os.path.join(OUT, 'ramdisk_new.raw'), dst],
                       capture_output=True, env=env)
    print('lz4 rc', r.returncode, (r.stdout + r.stderr)[-300:])
    if r.returncode != 0:
        raise SystemExit('lz4 failed')
    print('new lz4', os.path.getsize(dst), open(dst, 'rb').read(8).hex())

    # rebuild boot image via mkbootimg
    outimg = os.path.join(OUT, 'init_boot_mod.img')
    cmd = [PY, '-B', MK, '--header_version', '4',
           '--kernel', os.path.join(WORK, 'kernel'),
           '--ramdisk', dst, '--cmdline', '', '-o', outimg]
    r = subprocess.run(cmd, capture_output=True)
    print('mkbootimg rc', r.returncode, (r.stdout + r.stderr)[-500:])
    if r.returncode != 0:
        raise SystemExit('mkbootimg failed')
    print('new init_boot', os.path.getsize(outimg), hashlib.sha256(open(outimg, 'rb').read()).hexdigest())

    # digest check against stock descriptor
    import importlib.util
    PACK = r'D:\shuaji\mac-iso\extracted\TB710FU-UniXNU-27.3-Windows-RC1'
    AVB = os.path.join(PACK, 'tools', 'avbtool.py')
    spec = importlib.util.spec_from_file_location('avbtool', AVB); A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
    tool = A.Avb()
    BK = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319'

    def parse(path):
        ih = A.ImageHandler(path, read_only=True); ih.read(4); ih.seek(0)
        r = tool._parse_image(ih); ih._image.close(); return r

    _, mh, mdescs, _ = parse(os.path.join(BK, 'vbmeta_a.bin'))
    d17 = [d for d in mdescs if type(d).__name__ == 'AvbHashDescriptor' and d.partition_name == 'init_boot'][0]
    stock = open(os.path.join(BK, 'init_boot_a.bin'), 'rb').read()
    calc = hashlib.sha256(d17.salt + stock[:d17.image_size]).digest()
    print('stock digest verify:', calc == d17.digest, calc.hex()[:16], d17.digest.hex()[:16])
    if calc != d17.digest:
        raise SystemExit('digest formula mismatch')
    newdata = open(outimg, 'rb').read()
    newdig = hashlib.sha256(d17.salt + newdata).digest()
    print('new image_size', len(newdata), 'new digest', newdig.hex()[:16])
    print('image size % mod4096 =', len(newdata) % 4096)


if __name__ == '__main__':
    main()

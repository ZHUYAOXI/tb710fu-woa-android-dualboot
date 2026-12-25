#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build init_boot with ro.debuggable=1 in system/etc/ramdisk/build.prop (temporary root experiment)."""
import os
import struct
import subprocess
import sys

WORK = r'D:\shuaji\_work\initboot_stock'
OUT = r'D:\shuaji\_work\slotarm'
MK = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\tools\mkbootimg\mkbootimg.py'
CY = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\runtime\windows-x64\cygwin\bin'
LZ4 = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\runtime\windows-x64\cygwin\usr\local\bin\lz4.exe'
PY = sys.executable


def parse_cpio(d):
    ents = []; i = 0
    while i + 110 <= len(d):
        if d[i:i+6] not in (b'070701', b'070702'):
            raise SystemExit('bad cpio magic at %d' % i)
        hdr = d[i:i+110]
        f = [int(hdr[6 + j*8:6 + (j+1)*8], 16) for j in range(13)]
        ino, mode, uid, gid, nlink, mtime, filesize, devmajor, devminor, rdevmajor, rdevminor, namesize, chk = f
        name = d[i+110:i+110+namesize-1].decode('utf-8')
        i += 110 + namesize; i = (i + 3) & ~3
        data = d[i:i+filesize]; i += filesize; i = (i + 3) & ~3
        if name == 'TRAILER!!!':
            break
        ents.append(dict(ino=ino, mode=mode, uid=uid, gid=gid, nlink=nlink, mtime=mtime, data=data,
                         devmajor=devmajor, devminor=devminor, rdevmajor=rdevmajor, rdevminor=rdevminor, name=name))
    return ents


def build_cpio(ents):
    out = bytearray()
    for e in ents:
        name = e['name'].encode() + b'\0'
        hdr = ('070701' + ''.join('%08x' % v for v in (
            e['ino'], e['mode'], e['uid'], e['gid'], e['nlink'], e['mtime'], len(e['data']),
            e['devmajor'], e['devminor'], e['rdevmajor'], e['rdevminor'], len(name), 0))).encode()
        out += hdr + name
        out += b'\0' * ((-len(out)) % 4)
        out += e['data']
        out += b'\0' * ((-len(out)) % 4)
    out += b'070701' + b''.join(b'%08x' % v for v in (0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0)) + b'TRAILER!!!\0'
    out += b'\0' * ((-len(out)) % 4)
    return bytes(out)


def main():
    d = open(os.path.join(WORK, 'ramdisk.raw'), 'rb').read()
    ents = parse_cpio(d)
    bp = [e for e in ents if e['name'] == 'system/etc/ramdisk/build.prop'][0]
    print('build.prop before len', len(bp['data']))
    add = b'\n# debug temp root\nro.debuggable=1\nro.secure=0\nro.adb.secure=0\n'
    if b'ro.debuggable=1' not in bp['data']:
        bp['data'] = bp['data'] + add
    print('build.prop after len', len(bp['data']))
    raw = build_cpio(ents)
    rp = os.path.join(OUT, 'ramdisk_debug.raw')
    open(rp, 'wb').write(raw)
    env = dict(os.environ); env['PATH'] = CY + ';' + env.get('PATH', '')
    hp = os.path.join(OUT, 'ramdisk_debug.lz4')
    r = subprocess.run([LZ4, '-f', '-l', '-12', '--favor-decSpeed', rp, hp], capture_output=True, env=env)
    print('lz4', r.returncode)
    if r.returncode != 0:
        raise SystemExit('lz4 fail')
    outp = os.path.join(OUT, 'init_boot_debug.img')
    r = subprocess.run([PY, '-B', MK, '--header_version', '4', '--kernel', os.path.join(WORK, 'kernel'),
                        '--ramdisk', hp, '--cmdline', '', '-o', outp], capture_output=True)
    print('mkbootimg', r.returncode, r.stderr[-200:])
    if r.returncode != 0:
        raise SystemExit('mkbootimg fail')
    import hashlib
    print('init_boot_debug', os.path.getsize(outp), hashlib.sha256(open(outp, 'rb').read()).hexdigest())


if __name__ == '__main__':
    main()

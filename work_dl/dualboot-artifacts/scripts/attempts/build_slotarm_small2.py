#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Small static aarch64 ELF v2: read blobs from boot_a+40MiB (absolute LUN4 offsets) -> GPT."""
import os
import struct
from keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN

OUT = r'D:\shuaji\_work\odm'
BASE = 0x400000
CODE_OFF = 64 + 56
STR_OFF = 0x200
STR = BASE + STR_OFF
FILESIZE = 0x220
BOOT_A_LBA = 454454
BLOB_LBA = BOOT_A_LBA + 10240
OFF1 = BLOB_LBA * 4096
OFF2 = OFF1 + 139264


def imm(reg, val):
    lines = []
    for i in range(4):
        p = (val >> (16 * i)) & 0xffff
        if i == 0:
            lines.append('movz %s, #%d' % (reg, p))
        elif p:
            lines.append('movk %s, #%d, lsl #%d' % (reg, p, 16 * i))
    return '\n        '.join(lines)


def main():
    print('OFF1', OFF1, hex(OFF1), 'OFF2', OFF2, hex(OFF2))
    asm = f'''
        movn x0, #99
        movz x1, #{STR & 0xffff}
        movk x1, #{(STR >> 16) & 0xffff}, lsl #16
        movz x2, #2
        movz x3, #0
        movz x8, #56
        svc #0
        mov x19, x0
        sub sp, sp, #16, lsl #12
        sub sp, sp, #16, lsl #12
        sub sp, sp, #16, lsl #12
        sub sp, sp, #16, lsl #12
        mov x0, x19
        mov x1, sp
        movz x2, #0x2000
        movk x2, #2, lsl #16
        {imm('x3', OFF1)}
        movz x8, #67
        svc #0
        mov x0, x19
        mov x1, sp
        movz x2, #0x2000
        movk x2, #2, lsl #16
        movz x3, #0
        movz x8, #68
        svc #0
        mov x0, x19
        mov x1, sp
        movz x2, #0x2000
        movk x2, #2, lsl #16
        {imm('x3', OFF2)}
        movz x8, #67
        svc #0
        mov x0, x19
        mov x1, sp
        movz x2, #0x2000
        movk x2, #2, lsl #16
        movz x3, #0xe000
        movk x3, #0xffff, lsl #16
        movz x8, #68
        svc #0
        mov x0, x19
        movz x8, #82
        svc #0
        movz x0, #0
        movz x8, #94
        svc #0
    '''
    ks = Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN)
    enc, cnt = ks.asm(asm, addr=BASE + CODE_OFF)
    code = bytes(enc)
    print('code bytes', len(code), 'instr', cnt)
    buf = bytearray(FILESIZE)
    buf[0:16] = b'\x7fELF' + bytes([2, 1, 1, 0]) + bytes(8)
    struct.pack_into('<HHIQQQIHHHHHH', buf, 16, 2, 183, 1, BASE + CODE_OFF, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into('<IIQQQQQQ', buf, 64, 1, 5, 0, BASE, BASE, FILESIZE, FILESIZE, 0x1000)
    buf[CODE_OFF:CODE_OFF + len(code)] = code
    s = b'/dev/block/sde\0'
    buf[STR_OFF:STR_OFF + len(s)] = s
    out = os.path.join(OUT, 'slotarm_bin')
    open(out, 'wb').write(buf)
    os.chmod(out, 0o755)
    print('wrote', out, len(buf), 'entry', hex(BASE + CODE_OFF))


if __name__ == '__main__':
    main()

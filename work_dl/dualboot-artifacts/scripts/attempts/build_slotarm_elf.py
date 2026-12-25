#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a tiny static aarch64 ELF that pwrites the two GPT blobs into /dev/block/sde."""
import os
import struct
from keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN

OUT = r'D:\shuaji\_work\slotarm'
BASE = 0x400000
CODE_OFF = 64 + 56
BLOB0_OFF = 0x1000
BLOB0 = BASE + BLOB0_OFF
BLOB1_OFF = BLOB0_OFF + 139264
BLOB1 = BASE + BLOB1_OFF
STR_OFF = BLOB1_OFF + 139264
STR = BASE + STR_OFF
KMSG = STR + 0x40
FILESIZE = STR_OFF + 0x80


def main():
    blob0 = open(os.path.join(OUT, 'slotarm_blob_front.bin'), 'rb').read()
    blob1 = open(os.path.join(OUT, 'slotarm_blob_back.bin'), 'rb').read()
    assert len(blob0) == 139264 and len(blob1) == 139264
    dev = b'/dev/block/sde\0'
    kmsg = b'/dev/kmsg\0'
    msg = b'slotarm: wrote B-active GPT\n'

    asm = f'''
        movn x0, #99
        movz x1, #{STR & 0xffff}
        movk x1, #{(STR >> 16) & 0xffff}, lsl #16
        movz x2, #1
        movz x3, #0
        movz x8, #56
        svc #0
        mov x19, x0
        mov x0, x19
        movz x1, #{BLOB0 & 0xffff}
        movk x1, #{(BLOB0 >> 16) & 0xffff}, lsl #16
        movz x2, #0x2000
        movk x2, #2, lsl #16
        movz x3, #0
        movz x8, #68
        svc #0
        mov x0, x19
        movz x1, #{BLOB1 & 0xffff}
        movk x1, #{(BLOB1 >> 16) & 0xffff}, lsl #16
        movz x2, #0x2000
        movk x2, #2, lsl #16
        movz x3, #0xe000
        movk x3, #0xffff, lsl #16
        movz x8, #68
        svc #0
        mov x0, x19
        movz x8, #82
        svc #0
        movn x0, #99
        movz x1, #{KMSG & 0xffff}
        movk x1, #{(KMSG >> 16) & 0xffff}, lsl #16
        movz x2, #1
        movz x3, #0
        movz x8, #56
        svc #0
        mov x20, x0
        mov x0, x20
        movz x1, #{(STR + 0x80) & 0xffff}
        movk x1, #{((STR + 0x80) >> 16) & 0xffff}, lsl #16
        movz x2, #30
        movz x8, #64
        svc #0
        movz x0, #0
        movz x8, #94
        svc #0
    '''
    ks = Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN)
    enc, cnt = ks.asm(asm, addr=BASE + CODE_OFF)
    code = bytes(enc)
    print('code bytes', len(code), 'instructions', cnt)

    buf = bytearray(FILESIZE)
    # ELF header
    ei = b'\x7fELF' + bytes([2, 1, 1, 0]) + bytes(8)
    buf[0:16] = ei
    struct.pack_into('<HHIQQQIHHHHHH', buf, 16,
                     2, 183, 1, BASE + CODE_OFF, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    # program header
    struct.pack_into('<IIQQQQQQ', buf, 64,
                     1, 5, 0, BASE, BASE, FILESIZE, FILESIZE, 0x1000)
    buf[CODE_OFF:CODE_OFF + len(code)] = code
    buf[BLOB0_OFF:BLOB0_OFF + 139264] = blob0
    buf[BLOB1_OFF:BLOB1_OFF + 139264] = blob1
    buf[STR_OFF:STR_OFF + len(dev)] = dev
    buf[KMSG:KMSG + len(kmsg)] = kmsg
    msg_off = STR + 0x80
    buf[msg_off:msg_off + len(msg)] = msg

    out = os.path.join(OUT, 'slotarm_bin')
    open(out, 'wb').write(buf)
    os.chmod(out, 0o755)
    print('wrote', out, len(buf), 'entry', hex(BASE + CODE_OFF), 'blob0', hex(BLOB0), 'blob1', hex(BLOB1), 'str', hex(STR))


if __name__ == '__main__':
    main()

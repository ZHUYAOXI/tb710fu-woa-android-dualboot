#!/usr/bin/env python3
"""Inspect / expand Android sparse images (streaming, low memory).

Usage:
  python sparse_tool.py info IMAGE...
  python sparse_tool.py expand IN.sparse OUT.raw   (also verifies header CRC if present)
"""
import sys, struct, zlib

SPARSE_MAGIC = 0xED26FF3A
CHUNK_RAW, CHUNK_FILL, CHUNK_DONT_CARE, CHUNK_CRC32 = 0xCAC1, 0xCAC2, 0xCAC3, 0xCAC4
CHUNK_NAMES = {CHUNK_RAW: 'RAW', CHUNK_FILL: 'FILL', CHUNK_DONT_CARE: 'DONT_CARE', CHUNK_CRC32: 'CRC32'}


def read_header(f):
    hdr = f.read(28)
    if len(hdr) != 28:
        raise ValueError('short header')
    magic, major, minor, file_hdr_sz, chunk_hdr_sz, blk_sz, total_blks, total_chunks, checksum = struct.unpack('<IHHHHIIII', hdr)
    if magic != SPARSE_MAGIC:
        raise ValueError('not an Android sparse image: magic %#x' % magic)
    if file_hdr_sz > 28:
        f.seek(file_hdr_sz, 1)  # skip extra header bytes
    return dict(major=major, minor=minor, file_hdr_sz=file_hdr_sz, chunk_hdr_sz=chunk_hdr_sz, blk_sz=blk_sz,
                total_blks=total_blks, total_chunks=total_chunks, checksum=checksum)


def iter_chunks(f, h):
    for i in range(h['total_chunks']):
        ch = f.read(12)
        if len(ch) != 12:
            raise ValueError('short chunk header at chunk %d' % i)
        ctype, reserved, chunk_sz, total_sz = struct.unpack('<HHII', ch)
        if h['chunk_hdr_sz'] > 12:
            f.seek(h['chunk_hdr_sz'] - 12, 1)
        yield i, ctype, chunk_sz, total_sz


def info(path):
    with open(path, 'rb') as f:
        h = read_header(f)
        counts = {}
        out_blocks = 0
        body_bytes = 0
        for i, ctype, chunk_sz, total_sz in iter_chunks(f, h):
            counts[ctype] = counts.get(ctype, 0) + 1
            out_blocks += chunk_sz
            body_bytes += total_sz
            data_len = total_sz - h['chunk_hdr_sz']
            if ctype == CHUNK_RAW:
                f.seek(data_len, 1)
            elif ctype == CHUNK_FILL:
                f.seek(data_len, 1)
            elif ctype == CHUNK_DONT_CARE:
                pass
            elif ctype == CHUNK_CRC32:
                f.seek(data_len, 1)
            else:
                raise ValueError('unknown chunk type %#x' % ctype)
        print('%s: sparse v%d.%d blk=%d total_blks=%d total_chunks=%d out_bytes=%d (%0.2f GiB) checksum=0x%08x' % (
            path, h['major'], h['minor'], h['blk_sz'], h['total_blks'], h['total_chunks'],
            out_blocks * h['blk_sz'], out_blocks * h['blk_sz'] / 2**30, h['checksum']))
        print('   chunks:', ', '.join('%s=%d' % (CHUNK_NAMES.get(k, hex(k)), v) for k, v in counts.items()))
        if out_blocks != h['total_blks']:
            raise ValueError('chunk block sum %d != total_blks %d' % (out_blocks, h['total_blks']))
        return h


def expand(src, dst):
    h = info(src)
    written = 0
    crc = 0
    z = zlib.crc32
    with open(src, 'rb') as f, open(dst, 'wb') as o:
        read_header(f)
        zp = bytes(4 * 1024 * 1024)
        for i, ctype, chunk_sz, total_sz in iter_chunks(f, h):
            data_len = total_sz - h['chunk_hdr_sz']
            nbytes = chunk_sz * h['blk_sz']
            if ctype == CHUNK_RAW:
                if data_len != nbytes:
                    raise ValueError('RAW chunk data len %d != %d' % (data_len, nbytes))
                left = data_len
                while left:
                    b = f.read(min(left, 8 << 20))
                    if not b:
                        raise ValueError('unexpected EOF')
                    o.write(b)
                    crc = z(b, crc)
                    left -= len(b)
            elif ctype == CHUNK_FILL:
                v = f.read(4)
                if len(v) != 4 or data_len != 4:
                    raise ValueError('bad FILL chunk')
                block = (v * (65536 // 4))
                left = nbytes
                while left:
                    b = block[:min(left, len(block))]
                    o.write(b)
                    crc = z(b, crc)
                    left -= len(b)
            elif ctype == CHUNK_DONT_CARE:
                if data_len != 0:
                    f.seek(data_len, 1)
                left = nbytes
                while left:
                    b = zp[:min(left, len(zp))]
                    o.write(b)
                    crc = z(b, crc)
                    left -= len(b)
            elif ctype == CHUNK_CRC32:
                f.seek(data_len, 1)  # per-chunk CRC not needed for output
                continue   # does not count as output blocks
            else:
                raise ValueError('unknown chunk type %#x' % ctype)
            written += nbytes
    if written != h['total_blks'] * h['blk_sz']:
        raise ValueError('output bytes %d != expected %d' % (written, h['total_blks'] * h['blk_sz']))
    if h['checksum']:
        print('   output crc32=0x%08x header=0x%08x %s' % (crc & 0xffffffff, h['checksum'],
              'OK' if (crc & 0xffffffff) == h['checksum'] else 'MISMATCH'))
    print('   expanded -> %s (%d bytes)' % (dst, written))


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == 'info':
        for p in sys.argv[2:]:
            info(p)
    elif len(sys.argv) == 4 and sys.argv[1] == 'expand':
        expand(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
        sys.exit(2)

import struct, uuid, lzma, os, re

LZMA_GUID = 'ee4e5898-3914-4259-9d6e-dc7bd79403cf'

def align(v, a):
    return (v + a - 1) & ~(a - 1)

def parse_sections(buf, depth=0):
    """Return list of items: ('ui', str), ('pe32', bytes), ('te', bytes), ('raw', bytes),
       ('fv', list_of_ffs), ('ffs_list', list_of_ffs), ('tiano', bytes)."""
    out = []
    if depth > 8:
        return out
    i = 0
    n = len(buf)
    while i + 4 <= n:
        sz = buf[i] | (buf[i+1] << 8) | (buf[i+2] << 16)
        typ = buf[i+3]
        hdr = 4
        if sz == 0xffffff:
            if i + 8 > n: break
            sz = struct.unpack_from('<I', buf, i + 4)[0]
            hdr = 8
        if sz < hdr or i + sz > n:
            break
        body = bytes(buf[i+hdr:i+sz])
        if typ == 0x15:
            out.append(('ui', body.decode('utf-16le', 'ignore').split('\x00')[0]))
        elif typ == 0x10:
            out.append(('pe32', body))
        elif typ == 0x12:
            out.append(('te', body))
        elif typ == 0x19:
            # raw could be nested FV
            if len(body) > 0x48 and body[0x28:0x2c] == b'_FVH':
                out.append(('fv', parse_fv(body, depth + 1)))
            else:
                out.append(('raw', body))
        elif typ == 0x17:
            if len(body) > 0x48 and body[0x28:0x2c] == b'_FVH':
                out.append(('fv', parse_fv(body, depth + 1)))
        elif typ == 0x02:
            g = str(uuid.UUID(bytes_le=bytes(body[:16])))
            doff, attr = struct.unpack_from('<HH', body, 16)
            if g == LZMA_GUID and doff <= sz - hdr:
                rawc = buf[i + doff:i + sz]
                try:
                    dec = lzma.decompress(rawc, format=lzma.FORMAT_ALONE)
                    # dec may be sections or raw FV
                    if len(dec) > 0x48 and dec[0x28:0x2c] == b'_FVH':
                        out.append(('fv', parse_fv(dec, depth + 1)))
                    else:
                        out.extend(parse_sections(dec, depth + 1))
                except Exception:
                    pass
        elif typ == 0x01:
            ctype = body[4]
            if ctype == 0:
                out.extend(parse_sections(body[5:], depth + 1))
            else:
                out.append(('tiano', body))
        i = align(i + sz, 4)
    return out

def parse_fv(fv, depth=0):
    """Return list of ('ffs', guid_hex, ftype, items_list)."""
    out = []
    if len(fv) < 0x48 or fv[0x28:0x2c] != b'_FVH':
        return out
    hlen = struct.unpack_from('<H', fv, 0x30)[0]
    flen = struct.unpack_from('<Q', fv, 0x20)[0]
    pos = hlen
    while pos + 24 <= min(len(fv), flen):
        pos = align(pos, 8)
        if pos + 24 > len(fv):
            break
        hdr = fv[pos:pos+24]
        if hdr == b'\xff' * 24 or hdr == b'\x00' * 24:
            break
        ftype = hdr[18]
        attr = hdr[19]
        fsize = hdr[20] | (hdr[21] << 8) | (hdr[22] << 16)
        fhdr = 24
        if attr & 1:
            if pos + 32 > len(fv): break
            fsize = struct.unpack_from('<Q', fv, pos + 24)[0]
            fhdr = 32
        if fsize < fhdr or pos + fsize > len(fv):
            break
        body = fv[pos+fhdr:pos+fsize]
        guid = str(uuid.UUID(bytes_le=bytes(hdr[:16])))
        if ftype in (0x01, 0x02):
            # RAW or FREEFORM: might contain sections or be raw
            items = parse_sections(body, depth + 1)
            if not items:
                items = [('raw', body)]
        elif ftype == 0xf0:  # PAD
            items = []
        else:
            items = parse_sections(body, depth + 1)
        out.append(('ffs', guid, ftype, items))
        pos += fsize
    return out

def flatten_items(items):
    """Yield leaf tuples ('ui',s), ('pe32',b), ('raw',b), ('tiano',b) with owning FFS group context preserved externally."""
    for it in items:
        if it[0] == 'fv':
            for f in it[1]:
                yield ('subffs', f[0], f[2], f[3])
        elif it[0] == 'subffs':
            yield it
        else:
            yield it

def collect_modules(ffs_list):
    """Return list of dicts {guid, ui, pe32s:[bytes], raws:[bytes], tianos:[bytes], parent_guid}"""
    mods = []
    def handle_ffs(guid, ftype, items, parent=None):
        uis = [x[1] for x in items if x[0] == 'ui']
        pes = [x[1] for x in items if x[0] == 'pe32']
        raws = [x[1] for x in items if x[0] == 'raw']
        ts = [x[1] for x in items if x[0] == 'tiano']
        if uis or pes or raws or ts:
            mods.append({'guid': guid, 'ui': uis[0] if uis else '', 'pe32s': pes, 'raws': raws, 'tianos': ts, 'parent': parent})
        for it in items:
            if it[0] == 'fv':
                for f in it[1]:
                    handle_ffs(f[1], f[2], f[3], parent=guid)
    for f in ffs_list:
        handle_ffs(f[1], f[2], f[3])
    return mods

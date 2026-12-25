import os, struct, hashlib, json

OUT = r"D:\shuaji\work_dl\build"
STAGE = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage"
ESP_OUT = os.path.join(OUT, "w_esp.raw")
ESP_SZ = 285212672

src_esp = open(os.path.join(STAGE, "super_esp.raw"), "rb").read()
assert len(src_esp) == ESP_SZ
esp = bytearray(src_esp)

bps = struct.unpack_from("<H", esp, 11)[0]
spc = esp[13]
rsvd = struct.unpack_from("<H", esp, 14)[0]
nfats = esp[16]
spf = struct.unpack_from("<I", esp, 36)[0]
root_clus = struct.unpack_from("<I", esp, 44)[0]
assert bps == 4096 and spc == 1 and nfats == 2

fat_start_sec = rsvd
data_start_sec = rsvd + nfats * spf
clus_bytes = bps * spc

def fat_get(buf, c):
    return struct.unpack_from("<I", buf, fat_start_sec*bps + c*4)[0] & 0x0fffffff

def fat_set(buf, c, val):
    for fi in range(nfats):
        pos = (fat_start_sec + fi*spf)*bps + c*4
        old = struct.unpack_from("<I", buf, pos)[0]
        struct.pack_into("<I", buf, pos, (old & 0xf0000000) | (val & 0x0fffffff))

def clus_off(c):
    sec = data_start_sec + (c - 2) * spc
    return sec * bps

def read_chain(buf, c0):
    c = c0
    out = bytearray()
    seen = set()
    while 2 <= c < 0x0ffffff8:
        assert c not in seen
        seen.add(c)
        off = clus_off(c)
        out.extend(buf[off:off+clus_bytes])
        c = fat_get(buf, c)
    return bytes(out)

def decode_lfn_part(d):
    chars = []
    for a, b in ((1, 11), (14, 26), (28, 32)):
        for pos in range(a, b, 2):
            c = struct.unpack_from('<H', d, pos)[0]
            chars.append(chr(c))
    return ''.join(chars).split('\x00')[0].replace('\uffff', '')

def parse_entries_block(blk):
    ents = []
    lfn = []
    for off in range(0, len(blk), 32):
        d = blk[off:off+32]
        if d[0] == 0:
            break
        if (d[11] & 0x0f) == 0x0f:
            if d[0] & 0x40:
                lfn = []
            lfn.append((d[0] & 0x1f, decode_lfn_part(d)))
            continue
        if d[0] == 0xe5:
            lfn = []
            continue
        nm = ''
        if lfn:
            lfn.sort(key=lambda x: x[0])
            nm = ''.join(x[1] for x in lfn)
        lfn = []
        sb = bytes(d[0:8]).decode('ascii', 'ignore').rstrip(' ')
        sx = bytes(d[8:11]).decode('ascii', 'ignore').rstrip(' ')
        disp = nm if nm else (sb + ('.' + sx if sx else ''))
        clus = (struct.unpack_from('<H', d, 20)[0] << 16) | struct.unpack_from('<H', d, 26)[0]
        fsz = struct.unpack_from('<I', d, 28)[0]
        ents.append((disp, d[11], clus, fsz))
    return ents

def list_dir_clus(buf, c0):
    out = []
    c = c0
    seen = set()
    while 2 <= c < 0x0ffffff8 and c not in seen:
        seen.add(c)
        sec = data_start_sec + (c - 2) * spc
        out.extend(parse_entries_block(bytes(buf[sec*bps:(sec+spc)*bps])))
        c = fat_get(buf, c)
    return out

def find_path(buf, path):
    parts = [p for p in path.strip('/').split('/') if p]
    cur = root_clus
    for i, p in enumerate(parts):
        ents = list_dir_clus(buf, cur)
        matches = [e for e in ents if e[0].lower() == p.lower()]
        assert matches, f"not found {p} in {path}"
        e = matches[0]
        if i < len(parts) - 1:
            assert e[1] & 0x10
            cur = e[2]
        else:
            content = read_chain(buf, e[2])[:e[3]] if e[3] else b""
            return e[2], e[3], content
    return None

root_ents = list_dir_clus(esp, root_clus)
print("root before:", [(x[0], hex(x[1]), x[2], x[3]) for x in root_ents])

_, _, mu_before = find_path(esp, "/EFI/WOA/mu-p1-win11.bin")
_, _, bcd_before = find_path(esp, "/EFI/Microsoft/Boot/BCD")
_, _, bootmgfw_before = find_path(esp, "/EFI/Microsoft/Boot/bootmgfw.efi")
assert len(mu_before) == 4194416 and bcd_before[:4] == b"regf" and len(bootmgfw_before) == 3120648
print("template mu/BCD/bootmgfw verified OK")

# Ensure /slot_sw.bin does not already exist
assert not [x for x in root_ents if x[0].lower() == 'slot_sw.bin']

slot_sw = open(os.path.join(OUT, "slot_sw.bin"), "rb").read()
n_clus_needed = (len(slot_sw) + clus_bytes - 1) // clus_bytes

free_clus = []
max_clus = (len(esp)//bps - data_start_sec)//spc + 2
for c in range(2, max_clus):
    if fat_get(esp, c) == 0:
        free_clus.append(c)
        if len(free_clus) >= n_clus_needed:
            break
assert len(free_clus) >= n_clus_needed
alloc = free_clus[:n_clus_needed]
for i, c in enumerate(alloc):
    fat_set(esp, c, alloc[i+1] if i + 1 < len(alloc) else 0x0fffffff)

padded_data = slot_sw + b'\x00' * (len(alloc)*clus_bytes - len(slot_sw))
for i, c in enumerate(alloc):
    pos = clus_off(c)
    esp[pos:pos+clus_bytes] = padded_data[i*clus_bytes:(i+1)*clus_bytes]

dentry = bytearray(32)
dentry[0:11] = b"SLOT_SW BIN"
dentry[11] = 0x20
c0 = alloc[0]
struct.pack_into("<H", dentry, 20, (c0 >> 16) & 0xffff)
struct.pack_into("<H", dentry, 26, c0 & 0xffff)
struct.pack_into("<I", dentry, 28, len(slot_sw))

# Find free slot in root dir cluster chain (32-byte aligned)
root_chain = []
c = root_clus
while 2 <= c < 0x0ffffff8:
    root_chain.append(c)
    c = fat_get(esp, c)

free_pos = None
for ci, cc in enumerate(root_chain):
    off = clus_off(cc)
    for sub in range(0, clus_bytes, 32):
        b0 = esp[off + sub]
        if b0 == 0x00 or b0 == 0xe5:
            free_pos = ci * clus_bytes + sub
            break
    if free_pos is not None:
        break
assert free_pos is not None, "no free slot in root chain"

ci = free_pos // clus_bytes
co = free_pos % clus_bytes
physical = clus_off(root_chain[ci]) + co
esp[physical:physical+32] = dentry

# Update FSInfo free cluster count / next free (sector 1 in reserved area)
fsi_off = bps * 1
if struct.unpack_from('<I', esp, fsi_off)[0] == 0x41615252 and struct.unpack_from('<I', esp, fsi_off+484)[0] == 0xaa550000:
    nfree_old = struct.unpack_from('<I', esp, fsi_off+32)[0]
    nxt_old = struct.unpack_from('<I', esp, fsi_off+28)[0]
    if nfree_old != 0xffffffff:
        struct.pack_into('<I', esp, fsi_off+32, max(0, nfree_old - len(alloc)))
    if nxt_old != 0xffffffff:
        struct.pack_into('<I', esp, fsi_off+28, alloc[-1] + 1)
    print("FSInfo updated")

open(ESP_OUT, "wb").write(esp)
assert os.path.getsize(ESP_OUT) == ESP_SZ

# Independent verification on saved bytes
vb = open(ESP_OUT, "rb").read()
assert vb[fat_start_sec*bps:(fat_start_sec+spf)*bps] == vb[(fat_start_sec+spf)*bps:(fat_start_sec+2*spf)*bps], "FAT1 != FAT2"

_, _, ss_back = find_path(vb, "/slot_sw.bin")
assert ss_back == slot_sw, "slot_sw.bin content mismatch on readback!"
_, _, mu_after = find_path(vb, "/EFI/WOA/mu-p1-win11.bin")
_, _, bcd_after = find_path(vb, "/EFI/Microsoft/Boot/BCD")
_, _, bm_after = find_path(vb, "/EFI/Microsoft/Boot/bootmgfw.efi")
assert mu_after == mu_before and bcd_after == bcd_before and bm_after == bootmgfw_before
print("w_esp.raw verified: slot_sw.bin exact readback, mu/BCD/bootmgfw byte-identical, FAT1==FAT2, size =", ESP_SZ)

# Also verify BCD sentinel GUIDs inside w_esp BCD
import uuid
for g, lbl in [
    ("11111111-2222-3333-4444-555555555501", "disk"),
    ("11111111-2222-3333-4444-555555555502", "esp"),
    ("11111111-2222-3333-4444-555555555503", "win"),
]:
    cnt = bcd_after[0x1000:].count(uuid.UUID(g).bytes_le)
    assert cnt >= 1, f"missing BCD sentinel {lbl}"
    print(f"BCD sentinel {lbl} count >=0x1000: {cnt}")

# Update hashes manifest
hb_path = os.path.join(OUT, "build_hashes.json")
hb = json.load(open(hb_path)) if os.path.isfile(hb_path) else {}
hb["w_esp.raw"] = hashlib.sha256(vb).hexdigest()
hb["slot_sw.bin"] = hashlib.sha256(slot_sw).hexdigest()
open(hb_path, "w").write(json.dumps(hb, indent=2))
print("Saved hashes:", hb)

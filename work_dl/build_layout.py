import os, struct, zlib, uuid, json

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
os.makedirs(OUT, exist_ok=True)
SECTOR = 4096

# Fixed UniqueGUIDs (never change once chosen; BCD and GPT depend on them)
WESP_GUID = uuid.UUID("7b6c8d10-4e2a-4c91-9a51-2f6d1e8b3a01")
WIN_GUID  = uuid.UUID("7b6c8d10-4e2a-4c91-9a51-2f6d1e8b3a02")
ESP_TYPE  = uuid.UUID("C12A7328-F81F-11D2-BA4B-00A0C93EC93B").bytes_le
BASIC_TYPE = uuid.UUID("EBD0A0A2-B9E5-4433-87C0-68B6B72699C7").bytes_le

def fix_header(h, ecrc):
    h = bytearray(h)
    hsz = struct.unpack_from('<I', h, 12)[0]
    struct.pack_into('<I', h, 88, ecrc)
    struct.pack_into('<I', h, 16, 0)
    struct.pack_into('<I', h, 16, zlib.crc32(bytes(h[:hsz])) & 0xffffffff)
    out = bytearray(SECTOR)
    out[:len(h)] = h
    return bytes(out)

d0 = open(os.path.join(WORK, "lun0_head40.bin"), "rb").read()
h0p = d0[4096:8192]
my_lba0, alt_lba0, first_u0, last_u0 = struct.unpack_from('<4Q', h0p, 24)
el0 = struct.unpack_from('<Q', h0p, 72)[0]
n0, es0 = struct.unpack_from('<2I', h0p, 80)
assert n0 == 32 and es0 == 128 and el0 == 2

# LUN0 backup header from lun0_last2.bin (slot 1 is backup header)
dl0b = open(os.path.join(WORK, "lun0_last2.bin"), "rb").read()
hb0 = dl0b[4096:8192]
assert hb0[:8] == b"EFI PART"
bent_lba0 = struct.unpack_from('<Q', hb0, 72)[0]
assert bent_lba0 == 61390843, bent_lba0
assert alt_lba0 == 61390847

base_ents = bytearray(d0[el0*SECTOR : el0*SECTOR + n0*es0])
names0 = {}
for i in range(n0):
    nm = base_ents[i*es0+56 : i*es0+128].decode('utf-16le').split('\x00')[0]
    if nm:
        names0[nm] = i
    # zero flags byte54 only where we explicitly set later

iu = names0['userdata']
u_start = struct.unpack_from('<Q', base_ents, iu*es0+32)[0]
u_size_sectors = 16777216  # exactly 64 GiB
u_last = u_start + u_size_sectors - 1
struct.pack_into('<QQ', base_ents, iu*es0+32, u_start, u_last)

def set_entry(ents, idx, type_guid_le, uniq_guid_obj, first, last, name, flags=0):
    e = bytearray(128)
    e[0:16] = type_guid_le
    e[16:32] = uniq_guid_obj.bytes_le
    struct.pack_into('<QQQ', e, 32, first, last, flags)
    nb = name.encode('utf-16le')
    assert len(nb) <= 72
    e[56:56+len(nb)] = nb
    ents[idx*es0:(idx+1)*es0] = e

wesp_first = u_last + 1
wesp_sectors = 69632  # exact size of super_esp.raw = 285,212,672 bytes (272 MiB)
wesp_last = wesp_first + wesp_sectors - 1
win_first = wesp_last + 1
win_last = last_u0

assert win_last - win_first + 1 == 39438931

i_wesp = 14
i_win = 15
# verify slots 14 and 15 are unused in original
assert base_ents[i_wesp*es0:(i_wesp+1)*es0] == bytes(128)
assert base_ents[i_win*es0:(i_win+1)*es0] == bytes(128)

set_entry(base_ents, i_wesp, ESP_TYPE, WESP_GUID, wesp_first, wesp_last, "w_esp", 0)
set_entry(base_ents, i_win, BASIC_TYPE, WIN_GUID, win_first, win_last, "windows", 0)

iva = names0['vbmeta_system_a']
ivb = names0['vbmeta_system_b']

def make_l0_state(state):
    ents = bytearray(base_ents)
    if state == 'A':
        ents[iva*es0 + 54] = 0x04
        ents[ivb*es0 + 54] = 0x00
    else:
        ents[iva*es0 + 54] = 0x00
        ents[ivb*es0 + 54] = 0x04
    # check overlaps & bounds on all non-empty entries
    items = []
    for i in range(n0):
        e = ents[i*es0:(i+1)*es0]
        if e[:16] == bytes(16):
            continue
        f, l = struct.unpack_from('<QQ', e, 32)
        nm = e[56:128].decode('utf-16le').split('\x00')[0]
        assert first_u0 <= f <= l <= last_u0, f"out of bounds {nm} {f}..{l}"
        items.append((f, l, nm))
    items.sort()
    for k in range(1, len(items)):
        assert items[k-1][1] < items[k][0], f"overlap {items[k-1]} vs {items[k]}"
    ecrc = zlib.crc32(bytes(ents)) & 0xffffffff
    return bytes(ents), fix_header(h0p, ecrc), fix_header(hb0, ecrc), items

entA, hpA, hbA, itemsA = make_l0_state('A')
entB, hpB, hbB, itemsB = make_l0_state('B')
assert len(entA) == 4096 and len(hpA) == 4096 and len(hbA) == 4096

for name, data in [
    ('l0_ent_a.bin', entA), ('l0_ent_b.bin', entB),
    ('l0_hp_a.bin', hpA), ('l0_hp_b.bin', hpB),
    ('l0_hb_a.bin', hbA), ('l0_hb_b.bin', hbB),
]:
    open(os.path.join(OUT, name), 'wb').write(data)

print("LUN0 layout verified (no overlaps, within usable bounds):")
for f, l, nm in itemsB:
    print(f"  {nm:16s} LBA {f:9d} .. {l:9d}  ({(l-f+1)*4096/1024**3:.4f} GiB)")

manifest = {
    "device_chip_serial": "YOUR_DEVICE_SERIAL",
    "sector_size": 4096,
    "lun0_total_sectors": 61390848,
    "lun0_last_usable_lba": last_u0,
    "lun0_backup_header_lba": alt_lba0,
    "lun0_backup_entries_lba": bent_lba0,
    "lun4_total_sectors": 1048576,
    "lun4_backup_header_lba": 1048575,
    "lun4_backup_entries_lba": 1048571,
    "misc_lba": 9096,
    "misc_sectors": 256,
    "partitions_new_or_resized": {
        "userdata": {"start_lba": u_start, "sectors": u_size_sectors, "bytes": u_size_sectors*4096},
        "w_esp": {"start_lba": wesp_first, "sectors": wesp_sectors, "bytes": wesp_sectors*4096, "unique_guid": str(WESP_GUID), "type_guid": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"},
        "windows": {"start_lba": win_first, "sectors": win_last - win_first + 1, "bytes": (win_last - win_first + 1)*4096, "unique_guid": str(WIN_GUID), "type_guid": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"},
    }
}
open(os.path.join(OUT, "layout_manifest.json"), "w").write(json.dumps(manifest, indent=2))
print("windows bytes =", (win_last - win_first + 1)*4096, "GiB =", round((win_last-win_first+1)*4096/1024**3, 4))

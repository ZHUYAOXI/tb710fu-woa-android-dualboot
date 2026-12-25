import os, sys, struct, hashlib, shutil, subprocess, importlib.util, json

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
UK = r"D:\shuaji\TB710FU-WOA-unlockfree"
ASSETS = os.path.join(UK, "assets")
AVBTOOL = os.path.join(ASSETS, "avbtool.py")
TESTKEY_PEM = os.path.join(ASSETS, "testkey_rsa4096.pem")
TESTKEY_BIN = os.path.join(ASSETS, "testkey_rsa4096.bin")
TESTKEY_SHA1 = "2597c218aae470a130f61162feaae70afd97f011"
STAGE = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage"
BK = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"

# Ensure openssl is findable by avbtool
for cand in (
    r"C:\Program Files\Git\usr\bin",
    r"C:\Program Files\Git\mingw64\bin",
    r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\usr\bin",
    r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\mingw64\bin",
):
    if os.path.isfile(os.path.join(cand, "openssl.exe")):
        os.environ["PATH"] = cand + os.pathsep + os.environ.get("PATH", "")
        break
print("openssl in PATH:", shutil.which("openssl"), flush=True)
assert shutil.which("openssl"), "openssl.exe not found"

spec = importlib.util.spec_from_file_location("avbtool", AVBTOOL)
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
tool = A.Avb()

def parse_avb(path):
    ih = A.ImageHandler(path, read_only=True)
    r = tool._parse_image(ih)
    ih._image.close()
    return r

# =====================================================================
# 1. Patch U-Boot binary (woa_prep targets & slot refresh & default env)
# =====================================================================
ub = bytearray(open(os.path.join(WORK, "uboot_payload.bin"), "rb").read())
assert ub[0x38:0x3c] == b"ARMd"

# a) "super\0" at 0x10cbd5 -> "w_esp\0" (exact 6 bytes)
assert ub[0x10cbd5:0x10cbd5+6] == b"super\x00"
ub[0x10cbd5:0x10cbd5+6] = b"w_esp\x00"

# b) "userdata\0" at 0xf3809 (9 bytes with NUL) -> "windows\0\0" (9 bytes)
assert ub[0xf3809:0xf3809+9] == b"userdata\x00"
ub[0xf3809:0xf3809+9] = b"windows\x00\x00"

# c) "_a\0" at 0xf3806 (3 bytes) -> "_b\0" (mark _b slot successful in woa_prep)
assert ub[0xf3806:0xf3806+3] == b"_a\x00"
ub[0xf3806:0xf3806+3] = b"_b\x00"

# d) default_environment at 0xee1c3, exact array size 1413 bytes ([0xee1c3, 0xee748))
ENV_START = 0xee1c3
ENV_SIZE = 1413
assert ub[ENV_START:ENV_START+6] == b"stdin="

env_vars = [
    "stdin=serial,button-kbd",
    "stdout=vidconsole,serial",
    "stderr=vidconsole,serial",
    "serial_gadget=setenv stdin serial,button-kbd,usbacm; setenv stdout vidconsole,serial,usbacm; setenv stderr vidconsole,serial,usbacm",
    "serial_gadget_off=setenv stdin serial,button-kbd; setenv stdout vidconsole,serial; setenv stderr vidconsole,serial",
    "preboot=run serial_gadget; scsi scan; for d in 0 1 2 3 4 5 6 7; do if part number scsi ${d} w_esp we; then fatload scsi ${d}:${we} 0x980100000 /slot_sw.bin; fi; done",
    "win11_clear=mw.q 0x980008000 0 8; mw.q 0x980008100 0 8; mw.q 0x980008200 0 4; mw.q 0x98000C000 0 2; mw.q 0x980009000 0 130",
    "boot_win11=run win11_clear; woa_prep; for bootdev in 0 1 2 3 4 5 6 7; do if part number scsi ${bootdev} w_esp superpart; then if fatload scsi ${bootdev}:${superpart} 0x980100000 /EFI/WOA/mu-p1-win11.bin; then booti 0x980100000 - ${fdtcontroladdr}; fi; fi; done",
    "bootcmd=bootmenu 8",
    "bootmenu_default=0",
    "bootmenu_0=Windows 11=run boot_win11",
    "bootmenu_1=Android 16=go 0x980100000 1",
    "bootmenu_2=Resync Slot B=go 0x980100000 2",
    "bootmenu_3=Fastboot=run fastboot; pause",
    "bootmenu_4=EDL 9008=run edl",
    "bootmenu_5=U-Boot Shell=setenv bootcmd \"\"",
    "bootmenu_6=Power Off=poweroff",
    "menucmd=setenv bootcmd \"bootmenu 8\"; bootmenu -1",
    "button_cmd_0_name=Volume Down",
    "button_cmd_0=run menucmd",
    "fastboot=run serial_gadget_off; fastboot -l ${fastboot_addr_r} usb 0",
    "edl=run serial_gadget_off; qcom_edl",
]
env_blob = ("\x00".join(env_vars) + "\x00\x00").encode("ascii")
print(f"env vars={len(env_vars)}, env_blob bytes={len(env_blob)} / limit {ENV_SIZE}")
assert len(env_blob) <= ENV_SIZE, f"env too large: {len(env_blob)} > {ENV_SIZE}"
env_padded = env_blob + b"\x00" * (ENV_SIZE - len(env_blob))
assert env_padded[-2:] == b"\x00\x00"
ub[ENV_START:ENV_START+ENV_SIZE] = env_padded

# Verify ARM64 Image size field at offset 0x10 vs len(ub)
img_sz_hdr = struct.unpack_from("<Q", ub, 0x10)[0]
print(f"u-boot payload len={len(ub)}, ARM64 header image_size={img_sz_hdr}")
assert img_sz_hdr >= len(ub) and img_sz_hdr < 64*1024*1024

# Pack into v4 boot image using boot_a_resign.img as template
base_boot = os.path.join(STAGE, "boot_a_resign.img")
PART_SIZE = 100663296
bb = open(base_boot, "rb").read()
assert len(bb) == PART_SIZE and bb[:8] == b"ANDROID!"
_, bh0, bdescs0, _ = parse_avb(base_boot)
hdesc0 = [x for x in bdescs0 if type(x).__name__ == "AvbHashDescriptor"]
props0 = [x for x in bdescs0 if type(x).__name__ == "AvbPropertyDescriptor"]
assert len(hdesc0) == 1
hdesc0 = hdesc0[0]
print(f"base boot footer: rollback_index={bh0.rollback_index} loc={bh0.rollback_index_location} hdesc.image_size={hdesc0.image_size} orig rollback={hdesc0.rollback_index if hasattr(hdesc0,'rollback_index') else 'n/a'}")
print("base hash image_size vs page+kernel:", hdesc0.image_size, "expect", 4096 + len(ub) or "aligned")

hdr = bytearray(bb[:4096])
struct.pack_into("<I", hdr, 8, len(ub))   # kernel_size
struct.pack_into("<I", hdr, 12, 0)        # ramdisk_size = 0
hdr[44:44+1536] = b"\x00" * 1536          # clear cmdline

payload_cap = PART_SIZE - 1024 * 1024
raw = bytes(hdr) + bytes(ub)
assert len(raw) <= payload_cap
raw += b"\x00" * (payload_cap - len(raw))

boot_out = os.path.join(OUT, "boot_b_uboot.img")
shutil.copyfile(base_boot, boot_out)
r = subprocess.run([sys.executable, AVBTOOL, "erase_footer", "--image", boot_out], capture_output=True, text=True)
assert r.returncode == 0, r.stdout + r.stderr
after_erase_sz = os.path.getsize(boot_out)
print(f"boot_out size after erase_footer: {after_erase_sz} (expect {hdesc0.image_size})")
assert after_erase_sz == hdesc0.image_size, (after_erase_sz, hdesc0.image_size)
assert len(raw) == payload_cap
with open(boot_out, "r+b") as f:
    f.seek(0)
    f.write(raw)
assert os.path.getsize(boot_out) == payload_cap

# Use salt/props from base boot image; rollback_index and location from base footer (proven on this device)
rb_idx = bh0.rollback_index
rb_loc = 3
assert rb_loc == bh0.rollback_index_location, f"base loc {bh0.rollback_index_location} != 3"
print(f"signing boot_b: rollback_index={rb_idx}, location={rb_loc}, salt={hdesc0.salt.hex()[:16]}..., props={len(props0)}")

args2 = [sys.executable, AVBTOOL, "add_hash_footer", "--image", boot_out,
         "--partition_size", str(PART_SIZE), "--partition_name", "boot",
         "--hash_algorithm", "sha256", "--salt", hdesc0.salt.hex(),
         "--key", TESTKEY_PEM, "--algorithm", "SHA256_RSA4096",
         "--rollback_index", str(rb_idx),
         "--rollback_index_location", str(rb_loc)]
for p in props0:
    val = p.value.decode("utf-8") if isinstance(p.value, (bytes, bytearray)) else str(p.value)
    args2 += ["--prop", "%s:%s" % (p.key, val)]
r = subprocess.run(args2, capture_output=True, text=True, env=dict(os.environ))
assert r.returncode == 0, r.stdout + r.stderr
assert os.path.getsize(boot_out) == PART_SIZE

_, bh, bdescs, _ = parse_avb(boot_out)
assert bh.rollback_index == rb_idx and bh.rollback_index_location == 3
hd = [x for x in bdescs if type(x).__name__ == "AvbHashDescriptor"][0]
# Verify digest over image bytes
import zlib
img_bytes = open(boot_out, "rb").read()[:hd.image_size]
calc_digest = hashlib.sha256(hd.salt + img_bytes).digest()
assert calc_digest == hd.digest, "boot_b hash descriptor digest mismatch!"
print("boot_b_uboot.img built & AVB hash+rollback verified OK:", hashlib.sha256(open(boot_out,'rb').read()).hexdigest())

# =====================================================================
# 2. Build vbmeta_b (stock vbmeta_b descriptors with boot chain key -> testkey)
# =====================================================================
stock_vbm = os.path.join(BK, "vbmeta_b.bin")
f0, sh, sdescs, _ = parse_avb(stock_vbm)
pub = open(TESTKEY_BIN, "rb").read()
assert len(pub) == 1032 and hashlib.sha1(pub).hexdigest() == TESTKEY_SHA1

new_descs = []
replaced = 0
chain_names = []
for desc in sdescs:
    tn = type(desc).__name__
    if tn == "AvbChainPartitionDescriptor":
        chain_names.append(desc.partition_name)
    if tn == "AvbChainPartitionDescriptor" and desc.partition_name == "boot":
        nd = A.AvbChainPartitionDescriptor()
        nd.partition_name = desc.partition_name  # keep exact stock name ('boot' or 'boot_b')
        nd.rollback_index_location = 3
        nd.flags = desc.flags & ~0x0  # keep flags? cmd_build used flags=0; check stock flags:
        nd.flags = 0
        nd.public_key = pub
        new_descs.append(nd)
        replaced += 1
    else:
        new_descs.append(desc)
print("stock vbmeta_b chain partitions:", chain_names, "replaced boot chain:", replaced)
assert replaced == 1

vbmeta_blob = tool._generate_vbmeta_blob(
    algorithm_name="SHA256_RSA4096", key_path=TESTKEY_PEM, public_key_metadata_path=None,
    descriptors=new_descs, chain_partitions_use_ab=None, chain_partitions_do_not_use_ab=None,
    rollback_index=sh.rollback_index, flags=0, rollback_index_location=sh.rollback_index_location,
    props=None, props_from_file=None, kernel_cmdlines=None, setup_rootfs_from_kernel=None,
    ht_desc_to_setup=None, include_descriptors_from_image=None,
    signing_helper=None, signing_helper_with_files=None, release_string=None,
    append_to_release_string=None, required_libavb_version_minor=sh.required_libavb_version_minor)
assert len(vbmeta_blob) <= 65536
vbm_out = os.path.join(OUT, "vbmeta_b_testkey.img")
open(vbm_out, "wb").write(vbmeta_blob + b"\x00" * (65536 - len(vbmeta_blob)))
_, vh, vdescs, _ = parse_avb(vbm_out)
boot_desc = [d for d in vdescs if type(d).__name__ == "AvbChainPartitionDescriptor" and d.partition_name in ("boot", "boot_b")]
assert len(boot_desc) == 1
assert hashlib.sha1(boot_desc[0].public_key).hexdigest() == TESTKEY_SHA1
assert boot_desc[0].rollback_index_location == 3
assert len(vdescs) == len(sdescs)
print(f"vbmeta_b_testkey.img built OK ({len(vbmeta_blob)} B -> 65536 B, vbmeta rollback={vh.rollback_index}, descs={len(vdescs)})")

# =====================================================================
# 3. abl_b = CN279 ABL (zero-padded 1 MiB, sha256 verified)
# =====================================================================
abl_out = os.path.join(OUT, "abl_b_cn279.img")
shutil.copyfile(os.path.join(STAGE, "abl_a_cn279.img"), abl_out)
assert hashlib.sha256(open(abl_out, 'rb').read()).hexdigest() == "6cfa16e65c2dadd0fc557dd356e6c383c693b4c3b7f0a651d92bb9f6e38b74a8"
print("abl_b_cn279.img OK (1 MiB CN279, sha256 matches)")

# =====================================================================
# 4. w_esp.raw: exact copy of super_esp.raw (285,212,672 B) + /slot_sw.bin
# =====================================================================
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
print(f"FAT32 params: bps={bps} spc={spc} rsvd={rsvd} spf={spf} root_clus={root_clus} data_start_sec={data_start_sec}")

def fat_get(c):
    return struct.unpack_from("<I", esp, fat_start_sec*bps + c*4)[0] & 0x0fffffff

def fat_set(c, val):
    for fi in range(nfats):
        pos = (fat_start_sec + fi*spf)*bps + c*4
        struct.pack_into("<I", esp, pos, (struct.unpack_from("<I", esp, pos)[0] & 0xf0000000) | (val & 0x0fffffff))

def clus_off(c):
    sec = data_start_sec + (c - 2) * spc
    return sec * bps

def read_chain(c0):
    c = c0
    out = bytearray()
    seen = set()
    while 2 <= c < 0x0ffffff8:
        assert c not in seen
        seen.add(c)
        out.extend(esp[clus_off(c):clus_off(c)+clus_bytes])
        c = fat_get(c)
    return bytes(out)

def parse_dir_entries(data):
    ents = []
    for off in range(0, len(data), 32):
        d = data[off:off+32]
        if d[0] == 0:
            break
        if d[0] == 0xe5 or (d[11] & 0x0f) == 0x0f:
            continue
        name_raw = bytes(d[0:11])
        attr = d[11]
        clus = (struct.unpack_from("<H", d, 20)[0] << 16) | struct.unpack_from("<H", d, 26)[0]
        fsize = struct.unpack_from("<I", d, 28)[0]
        ents.append((name_raw.decode('ascii', 'replace'), attr, clus, fsize, off))
    return ents

# list root directory
root_data = read_chain(root_clus)
root_ents = parse_dir_entries(root_data)
print("root dir entries before:", [(e[0].strip(), hex(e[1]), e[2], e[3]) for e in root_ents])

def find_path(path):
    parts = [p for p in path.strip('/').split('/') if p]
    cur_clus = root_clus
    for idx, p in enumerate(parts):
        # match 8.3 short name roughly by first part or compare formatted name
        dd = read_chain(cur_clus)
        ents = parse_dir_entries(dd)
        want_base, want_ext = (p.split('.') + [''])[:2] if '.' in p else (p, '')
        target83 = (want_base.upper().ljust(8)[:8] + want_ext.upper().ljust(3)[:3])
        found = None
        for name_raw, attr, clus, fsize, off in ents:
            # reconstruct raw 11-byte name
            raw11 = (want_base.upper().ljust(8)[:8] + want_ext.upper().ljust(3)[:3]).encode('ascii')
            # compare raw bytes at offset off
            actual11 = bytes(dd[off:off+11])
            if actual11 == target83.encode('ascii'):
                found = (attr, clus, fsize, off)
                break
        assert found is not None, f"not found in FAT: {p} (target83={target83})"
        attr, clus, fsize, off = found
        if idx < len(parts) - 1:
            assert attr & 0x10, f"{p} is not a directory"
            cur_clus = clus
        else:
            content = read_chain(clus)[:fsize] if fsize > 0 else b""
            return attr, clus, fsize, content, (dd, off)
    return None

# Verify existing critical files in w_esp.raw
_, _, mu_sz, mu_data, _ = find_path("/EFI/WOA/mu-p1-win11.bin")
assert mu_sz == 4194416 and len(mu_data) == mu_sz
_, _, bcd_sz, bcd_data, _ = find_path("/EFI/Microsoft/Boot/BCD")
assert bcd_sz == 12288 and bcd_data[:4] == b"regf"
print("Verified existing /EFI/WOA/mu-p1-win11.bin (4,194,416 B) and BCD (12,288 B) in w_esp template")

# Add /slot_sw.bin (8.3 short name SLOT_SW BIN) to root directory
slot_sw = open(os.path.join(OUT, "slot_sw.bin"), "rb").read()
n_clus_needed = (len(slot_sw) + clus_bytes - 1) // clus_bytes

# Find free clusters (FAT entry == 0)
free_clus = []
max_clus = (data_start_sec and (len(esp)//bps - data_start_sec)//spc) + 2
for c in range(2, max_clus):
    if fat_get(c) == 0:
        free_clus.append(c)
        if len(free_clus) >= n_clus_needed:
            break
assert len(free_clus) >= n_clus_needed, "not enough free clusters in FAT32 root data"
alloc = free_clus[:n_clus_needed]
for i, c in enumerate(alloc):
    fat_set(c, alloc[i+1] if i + 1 < len(alloc) else 0x0fffffff)

# Write file data into clusters
padded_data = slot_sw + b'\x00' * (len(alloc)*clus_bytes - len(slot_sw))
for i, c in enumerate(alloc):
    pos = clus_off(c)
    esp[pos:pos+clus_bytes] = padded_data[i*clus_bytes:(i+1)*clus_bytes]

# Build 32-byte short dir entry
dentry = bytearray(32)
dentry[0:11] = b"SLOT_SW BIN"
dentry[11] = 0x20  # archive
c0 = alloc[0]
struct.pack_into("<H", dentry, 20, (c0 >> 16) & 0xffff)
struct.pack_into("<H", dentry, 26, c0 & 0xffff)
struct.pack_into("<I", dentry, 28, len(slot_sw))

# Find free slot in root dir chain: scan root_data bytes directly including 0xE5 and 0x00 slots
free_pos = None
for off in range(0, len(root_data), 32):
    b0 = root_data[off]
    if b0 == 0x00 or b0 == 0xe5:
        # must ensure no subsequent non-empty entries after a 0x00 terminator if inserting into 0xE5? inserting at first free is always safe
        # BUT if b0==0x00, entries AFTER it are all ignored by readers (directory ends here). We must NOT place after 0x00; first 0x00 is end of entries so inserting here is fine!
        free_pos = off
        break
assert free_pos is not None, "root dir has no free slot in current clusters"

# Write dentry into root chain physical clusters
root_chain = []
c = root_clus
while 2 <= c < 0x0ffffff8:
    root_chain.append(c)
    c = fat_get(c)
pos_in_chain = free_pos
ci = pos_in_chain // clus_bytes
co = pos_in_chain % clus_bytes
physical = clus_off(root_chain[ci]) + co
esp[physical:physical+32] = dentry

# Update FSInfo free cluster count & next free hint if valid FSInfo at sector 1
fsi_off = bps * 1
if struct.unpack_from('<I', esp, fsi_off)[0] == 0x41615252 and struct.unpack_from('<I', esp, fsi_off+484)[0] == 0xaa550000:
    nfree_old = struct.unpack_from('<I', esp, fsi_off+32)[0]
    nxt_old = struct.unpack_from('<I', esp, fsi_off+28)[0]
    if nfree_old != 0xffffffff:
        struct.pack_into('<I', esp, fsi_off+32, max(0, nfree_old - len(alloc)))
    if nxt_old != 0xffffffff:
        new_nxt = alloc[-1] + 1
        struct.pack_into('<I', esp, fsi_off+28, new_nxt)
    # recompute FSInfo checksum? FSInfo in FAT32 spec has NO checksum (only signatures + free count + next free)
    print(f"Updated FSInfo: free {nfree_old} -> {max(0, nfree_old - len(alloc))}, next {nxt_old} -> {alloc[-1]+1}")

open(ESP_OUT, "wb").write(esp)
assert os.path.getsize(ESP_OUT) == ESP_SZ

# ---- Read back and verify via independent FAT reader on saved file ----
verify = open(ESP_OUT, 'rb').read()
# use fresh parser closure on `verify`
esp_backup = esp
# quick standalone verification using our functions against `verify`
def v_fat_get(c):
    return struct.unpack_from("<I", verify, fat_start_sec*bps + c*4)[0] & 0x0fffffff
def v_chain_bytes(c0, size=None):
    c = c0
    out = bytearray()
    while 2 <= c < 0x0ffffff8:
        sec = data_start_sec + (c - 2)*spc
        out.extend(verify[sec*bps:(sec+spc)*bps])
        c = v_fat_get(c)
    return bytes(out) if size is None else bytes(out[:size])

# find SLOT_SW BIN in root
c = root_clus
found_ent = None
while 2 <= c < 0x0ffffff8 and not found_ent:
    sec = data_start_sec + (c - 2)*spc
    blk = verify[sec*bps:(sec+spc)*bps]
    for off in range(0, len(blk), 32):
        if blk[off] == 0:
            break
        if blk[off:off+11] == b"SLOT_SW BIN":
            found_ent = blk[off:off+32]
            break
    c = v_fat_get(c)
assert found_ent is not None, "slot_sw.bin dir entry missing on readback!"
c_hi, c_lo, fsz = struct.unpack_from("<H", found_ent, 20)[0], struct.unpack_from("<H", found_ent, 26)[0], struct.unpack_from("<I", found_ent, 28)[0]
c_start = (c_hi << 16) | c_lo
rb_data = v_chain_bytes(c_start, fsz)
assert fsz == len(slot_sw) and rb_data == slot_sw, "slot_sw.bin readback mismatch!"
# verify FAT1 == FAT2
f1 = verify[fat_start_sec*bps:(fat_start_sec+spf)*bps]
f2 = verify[(fat_start_sec+spf)*bps:(fat_start_sec+2*spf)*bps]
assert f1 == f2, "FAT1 != FAT2!"
print("w_esp.raw verified: /slot_sw.bin readback sha256 ==", hashlib.sha256(rb_data).hexdigest(), "FAT1==FAT2 OK, size", ESP_SZ)

open(os.path.join(OUT, "build_hashes.json"), "w").write(json.dumps({
    "boot_b_uboot.img": hashlib.sha256(open(boot_out, 'rb').read()).hexdigest(),
    "vbmeta_b_testkey.img": hashlib.sha256(open(vbm_out, 'rb').read()).hexdigest(),
    "abl_b_cn279.img": hashlib.sha256(open(abl_out, 'rb').read()).hexdigest(),
    "w_esp.raw": hashlib.sha256(open(ESP_OUT, 'rb').read()).hexdigest(),
    "slot_sw.bin": hashlib.sha256(slot_sw).hexdigest(),
}, indent=2))
print("ALL IMAGES BUILT AND VERIFIED IN", OUT)

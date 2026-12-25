import os, sys, struct, hashlib, shutil, subprocess, zlib, importlib.util

WORK = r"D:\shuaji\work_dl"; OUT = os.path.join(WORK, "build")
BK = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"
UK = r"D:\shuaji\TB710FU-WOA-unlockfree"; ASSETS = os.path.join(UK, "assets")
AVBTOOL = os.path.join(ASSETS, "avbtool.py"); TESTKEY_PEM = os.path.join(ASSETS, "testkey_rsa4096.pem")
TESTKEY_BIN = os.path.join(ASSETS, "testkey_rsa4096.bin")
TESTKEY_SHA1 = "2597c218aae470a130f61162feaae70afd97f011"

for cand in (r"C:\Program Files\Git\usr\bin", r"C:\Program Files\Git\mingw64\bin",
             r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\usr\bin",
             r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\mingw64\bin"):
    if os.path.isfile(os.path.join(cand, "openssl.exe")):
        os.environ["PATH"] = cand + os.pathsep + os.environ.get("PATH", "")
        break

spec = importlib.util.spec_from_file_location('avbtool', AVBTOOL)
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A); tool = A.Avb()


def parse(p):
    ih = A.ImageHandler(p, read_only=True); r = tool._parse_image(ih); ih._image.close(); return r


def sha256_file(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


pub = open(TESTKEY_BIN, 'rb').read()
assert len(pub) == 1032 and hashlib.sha1(pub).hexdigest() == TESTKEY_SHA1
print("testkey pub sha1:", hashlib.sha1(pub).hexdigest()[:12])

# ---------- 1. stock LUN4 GPT blobs extraction ----------
h40 = open(os.path.join(WORK, 'lun4_head40.bin'), 'rb').read()
b40 = open(os.path.join(WORK, 'lun4_back40.bin'), 'rb').read()
hp = h40[4096:8192]
ent = h40[8192:8192 + 12288]
assert hp[:8] == b'EFI PART'
nent, esz = struct.unpack_from('<II', hp, 80)
assert (nent, esz) == (96, 128)
ecrc = struct.unpack_from('<I', hp, 88)[0]
assert ecrc == (zlib.crc32(ent) & 0xffffffff), "stock primary entries crc mismatch"
# b40 is actually LUN0 head; don't use it. Build stock-like backup header from stock primary header:
# backup header: my_lba=1048575, alternate_lba=1, partition_entry_lba=1048571; same entries CRC; recompute header CRC
cur = struct.unpack_from('<Q', hp, 24)[0]
alt = struct.unpack_from('<Q', hp, 32)[0]
elba = struct.unpack_from('<Q', hp, 72)[0]
print("stock LUN4 primary header: cur=%d alt=%d ent_lba=%d" % (cur, alt, elba))
assert cur == 1 and alt == 1048575 and elba == 2
hb = bytearray(hp)
struct.pack_into('<Q', hb, 24, 1048575)   # my_lba
struct.pack_into('<Q', hb, 32, 1)         # alternate_lba
struct.pack_into('<Q', hb, 72, 1048571)   # partition_entry_lba
hsize = struct.unpack_from('<I', hb, 12)[0]
struct.pack_into('<I', hb, 16, 0)
hc = zlib.crc32(bytes(hb[:hsize])) & 0xffffffff
struct.pack_into('<I', hb, 16, hc)
hb = bytes(hb)
open(os.path.join(OUT, 'l4_stock_ent.bin'), 'wb').write(ent)
open(os.path.join(OUT, 'l4_stock_hp.bin'), 'wb').write(hp)
open(os.path.join(OUT, 'l4_stock_hb.bin'), 'wb').write(hb)
print("stock LUN4 GPT blobs saved (ent sha=%s hb_hcrc=0x%08x)" % (hashlib.sha256(ent).hexdigest()[:12], hc))

# ---------- 2. boot_a_android_testkey.img (stock kernel re-signed testkey, rloc=3) ----------
src = os.path.join(BK, 'boot_a.bin')
_, sh0, ds0, _ = parse(src)
hd0 = [d for d in ds0 if type(d).__name__ == 'AvbHashDescriptor'][0]
props0 = [d for d in ds0 if type(d).__name__ == 'AvbPropertyDescriptor']
boot_out = os.path.join(OUT, 'boot_a_android_testkey.img')
shutil.copyfile(src, boot_out)
r = subprocess.run([sys.executable, AVBTOOL, 'erase_footer', '--image', boot_out], capture_output=True, text=True)
assert r.returncode == 0, r.stdout + r.stderr
assert os.path.getsize(boot_out) == hd0.image_size, (os.path.getsize(boot_out), hd0.image_size)
# check payload equals stock payload
assert open(boot_out, 'rb').read() == open(src, 'rb').read(hd0.image_size)
args = [sys.executable, AVBTOOL, 'add_hash_footer', '--image', boot_out, '--partition_size', '100663296',
        '--partition_name', 'boot', '--hash_algorithm', 'sha256', '--salt', hd0.salt.hex(),
        '--key', TESTKEY_PEM, '--algorithm', 'SHA256_RSA4096',
        '--rollback_index', str(sh0.rollback_index), '--rollback_index_location', '3']
seen = set()
for p in props0:
    val = p.value.decode() if isinstance(p.value, (bytes, bytearray)) else str(p.value)
    k = (p.key, val)
    if k in seen:
        continue
    seen.add(k)
    args += ['--prop', '%s:%s' % k]
r = subprocess.run(args, capture_output=True, text=True, env=dict(os.environ))
assert r.returncode == 0, (r.stdout + r.stderr)[-800:]
assert os.path.getsize(boot_out) == 100663296
_, bh, bds, _ = parse(boot_out)
hd = [d for d in bds if type(d).__name__ == 'AvbHashDescriptor'][0]
bb = open(boot_out, 'rb').read()
assert hashlib.sha256(hd.salt + bb[:hd.image_size]).digest() == hd.digest, "boot_a hash mismatch"
vboff = struct.unpack_from('>Q', bb[-64:], 12)[0]
vb = bb[vboff:vboff + 256 + bh.authentication_data_block_size + bh.auxiliary_data_block_size]
assert A.verify_vbmeta_signature(bh, vb), "boot_a sig invalid"
aux = 256 + bh.authentication_data_block_size
bpk = vb[aux + bh.public_key_offset:aux + bh.public_key_offset + bh.public_key_size]
assert bpk == pub
print("[OK] boot_a_android_testkey.img: rb=%d rloc=%d sig=testkey payload==stock sha=%s" % (
    bh.rollback_index, bh.rollback_index_location, hashlib.sha256(bb).hexdigest()[:16]))

# ---------- 3. vbmeta_system_a_testkey.img ----------
_, shs, dss, _ = parse(os.path.join(BK, 'vbmeta_system_a.bin'))
blob = tool._generate_vbmeta_blob(algorithm_name='SHA256_RSA4096', key_path=TESTKEY_PEM, public_key_metadata_path=None,
    descriptors=dss, chain_partitions_use_ab=None, chain_partitions_do_not_use_ab=None,
    rollback_index=1788566400, flags=0, rollback_index_location=0,
    props=None, props_from_file=None, kernel_cmdlines=None, setup_rootfs_from_kernel=None,
    ht_desc_to_setup=None, include_descriptors_from_image=None, signing_helper=None, signing_helper_with_files=None,
    release_string=None, append_to_release_string=None, required_libavb_version_minor=shs.required_libavb_version_minor)
vsa_out = os.path.join(OUT, 'vbmeta_system_a_testkey.img')
open(vsa_out, 'wb').write(blob + b'\x00' * (65536 - len(blob)))
_, vh, vds, _ = parse(vsa_out)
b = open(vsa_out, 'rb').read()
vbb = b[:256 + vh.authentication_data_block_size + vh.auxiliary_data_block_size]
assert A.verify_vbmeta_signature(vh, vbb)
print("[OK] vbmeta_system_a_testkey.img: descs=%d rb=%d rloc=%d sig=ok sha=%s" % (
    len(vds), vh.rollback_index, vh.rollback_index_location, hashlib.sha256(b).hexdigest()[:16]))

# ---------- 4. vbmeta_a_community.img (testkey chains: boot + vbmeta_system; OEM recovery) ----------
_, sha_, dsa, _ = parse(os.path.join(BK, 'vbmeta_a.bin'))
newds = []
for d in dsa:
    tn = type(d).__name__
    if tn == 'AvbChainPartitionDescriptor' and d.partition_name == 'boot':
        nd = A.AvbChainPartitionDescriptor(); nd.partition_name = 'boot'; nd.rollback_index_location = 3; nd.flags = 0; nd.public_key = pub
        newds.append(nd)
    elif tn == 'AvbChainPartitionDescriptor' and d.partition_name == 'vbmeta_system':
        nd = A.AvbChainPartitionDescriptor(); nd.partition_name = 'vbmeta_system'; nd.rollback_index_location = 2; nd.flags = 0; nd.public_key = pub
        newds.append(nd)
    else:
        newds.append(d)
blob = tool._generate_vbmeta_blob(algorithm_name='SHA256_RSA4096', key_path=TESTKEY_PEM, public_key_metadata_path=None,
    descriptors=newds, chain_partitions_use_ab=None, chain_partitions_do_not_use_ab=None,
    rollback_index=sha_.rollback_index, flags=sha_.flags, rollback_index_location=sha_.rollback_index_location,
    props=None, props_from_file=None, kernel_cmdlines=None, setup_rootfs_from_kernel=None,
    ht_desc_to_setup=None, include_descriptors_from_image=None, signing_helper=None, signing_helper_with_files=None,
    release_string=None, append_to_release_string=None, required_libavb_version_minor=sha_.required_libavb_version_minor)
va_out = os.path.join(OUT, 'vbmeta_a_community.img')
open(va_out, 'wb').write(blob + b'\x00' * (65536 - len(blob)))
_, vh2, vds2, _ = parse(va_out)
b2 = open(va_out, 'rb').read()
vb2 = b2[:256 + vh2.authentication_data_block_size + vh2.auxiliary_data_block_size]
assert A.verify_vbmeta_signature(vh2, vb2)
print("[OK] vbmeta_a_community.img: descs=%d rb=%d rloc=%d sig=ok sha=%s" % (
    len(vds2), vh2.rollback_index, vh2.rollback_index_location, hashlib.sha256(b2).hexdigest()[:16]))

# ---------- 5. cross-check chain ----------
chains = {d.partition_name: d for d in vds2 if type(d).__name__ == 'AvbChainPartitionDescriptor'}
assert hashlib.sha1(chains['boot'].public_key).hexdigest() == TESTKEY_SHA1
assert hashlib.sha1(chains['vbmeta_system'].public_key).hexdigest() == TESTKEY_SHA1
assert hashlib.sha1(chains['recovery'].public_key).hexdigest().startswith('8fcb')
print("chain keys:", {k: hashlib.sha1(v.public_key).hexdigest()[:10] for k, v in chains.items()},
      "rloc:", {k: v.rollback_index_location for k, v in chains.items()})
# boot_a_android under chain
assert bh.rollback_index_location == chains['boot'].rollback_index_location == 3
assert bpk == chains['boot'].public_key
# vbmeta_system_a_testkey embedded key == chain key
aux2 = 256 + vh.authentication_data_block_size
vpk2 = vbb[aux2 + vh.public_key_offset:aux2 + vh.public_key_offset + vh.public_key_size]
assert vpk2 == chains['vbmeta_system'].public_key
# recovery_a stock under OEM chain
_, rh, rds, _ = parse(os.path.join(BK, 'recovery_a.bin'))
rb = open(os.path.join(BK, 'recovery_a.bin'), 'rb').read()
vo = struct.unpack_from('>Q', rb[-64:], 12)[0]
rvb = rb[vo:vo + 256 + rh.authentication_data_block_size + rh.auxiliary_data_block_size]
assert A.verify_vbmeta_signature(rh, rvb)
raux = 256 + rh.authentication_data_block_size
rpk = rvb[raux + rh.public_key_offset:raux + rh.public_key_offset + rh.public_key_size]
assert rpk == chains['recovery'].public_key
print("[OK] chain cross-check: boot->testkey, vbmeta_system->testkey, recovery->OEM all match")

# hash descriptors in vbmeta_a vs stock backups
for d in vds2:
    if type(d).__name__ == 'AvbHashDescriptor':
        fp = os.path.join(BK, d.partition_name + '_a.bin')
        data = open(fp, 'rb').read()[:d.image_size]
        ok = hashlib.sha256(d.salt + data).digest() == d.digest
        print("   vbmeta_a HASH %-12s match_%s_stock=%s" % (d.partition_name, 'a', ok))
        assert ok
# hash descriptors in vbmeta_system_a vs stock backups
for d in vds:
    if type(d).__name__ == 'AvbHashDescriptor':
        fp = os.path.join(BK, d.partition_name + '_a.bin')
        if os.path.exists(fp):
            data = open(fp, 'rb').read()[:d.image_size]
            ok = hashlib.sha256(d.salt + data).digest() == d.digest
            print("   vbmeta_system_a HASH %-10s match_%s_stock=%s" % (d.partition_name, 'a', ok))
            assert ok
        else:
            print("   vbmeta_system_a HASH %-10s (no backup file %s)" % (d.partition_name, fp))
print("ALL OFFLINE BUILDS AND CHECKS DONE")

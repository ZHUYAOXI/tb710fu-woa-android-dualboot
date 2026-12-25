import os, struct, zlib, hashlib, importlib.util

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
BK = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"
AVB = r"D:\shuaji\TB710FU-WOA-unlockfree\assets\avbtool.py"
TESTKEY_PEM = r"D:\shuaji\TB710FU-WOA-unlockfree\assets\testkey_rsa4096.pem"
os.environ["PATH"] = r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\usr\bin" + os.pathsep + os.environ.get("PATH", "")

spec = importlib.util.spec_from_file_location('avbtool', AVB)
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
tool = A.Avb()


def parse(path):
    ih = A.ImageHandler(path, read_only=True)
    r = tool._parse_image(ih)
    ih._image.close()
    return r


def main():
    # ---------- 1. minimal vbmeta_b: drop vbmeta_system chain + all hashtree descriptors ----------
    src = os.path.join(OUT, 'vbmeta_b_testkey.img')  # stock 23 descs, boot chain already testkey
    _, h, ds, _ = parse(src)
    drop_names = {'odm', 'system_dlkm', 'vendor', 'vendor_dlkm'}
    keep = []
    dropped = []
    for d in ds:
        tn = type(d).__name__
        if tn == 'AvbHashtreeDescriptor' and d.partition_name in drop_names:
            dropped.append('HTREE ' + d.partition_name)
            continue
        if tn == 'AvbChainPartitionDescriptor' and d.partition_name == 'vbmeta_system':
            dropped.append('CHAIN vbmeta_system')
            continue
        keep.append(d)
    print("dropped:", dropped)
    print("kept %d descriptors (was %d)" % (len(keep), len(ds)))
    blob = tool._generate_vbmeta_blob(
        algorithm_name='SHA256_RSA4096', key_path=TESTKEY_PEM, public_key_metadata_path=None,
        descriptors=keep, chain_partitions_use_ab=None, chain_partitions_do_not_use_ab=None,
        rollback_index=h.rollback_index, flags=h.flags, rollback_index_location=h.rollback_index_location,
        props=None, props_from_file=None, kernel_cmdlines=None, setup_rootfs_from_kernel=None,
        ht_desc_to_setup=None, include_descriptors_from_image=None,
        signing_helper=None, signing_helper_with_files=None, release_string=None,
        append_to_release_string=None, required_libavb_version_minor=h.required_libavb_version_minor)
    assert len(blob) <= 65536
    out_vb = os.path.join(OUT, 'vbmeta_b_min.img')
    open(out_vb, 'wb').write(blob + b'\0' * (65536 - len(blob)))
    print("wrote", out_vb, "sha256", hashlib.sha256(open(out_vb, 'rb').read()).hexdigest())

    # verify: reparse, signature valid, boot chain verifies our U-Boot image
    _, h2, ds2, _ = parse(out_vb)
    assert len(ds2) == len(keep)
    ih = A.ImageHandler(out_vb, read_only=True)
    ih.seek(0)
    vb = ih.read(h2.SIZE + h2.authentication_data_block_size + h2.auxiliary_data_block_size)
    ih._image.close()
    assert A.verify_vbmeta_signature(h2, vb), "new vbmeta_b_min signature invalid!"
    chain = {d.partition_name: d for d in ds2 if type(d).__name__ == 'AvbChainPartitionDescriptor'}
    print("descriptors now:")
    for d in ds2:
        tn = type(d).__name__
        if tn == 'AvbChainPartitionDescriptor':
            print("   CHAIN %-10s rloc=%d key_sha1=%s" % (d.partition_name, d.rollback_index_location, hashlib.sha1(d.public_key).hexdigest()[:12]))
        elif tn == 'AvbHashDescriptor':
            print("   HASH  %-10s size=%d" % (d.partition_name, d.image_size))
        else:
            print("   ", tn, getattr(d, 'key', ''))
    assert 'vbmeta_system' not in chain
    assert not any(type(d).__name__ == 'AvbHashtreeDescriptor' for d in ds2)
    tool.verify_image(os.path.join(OUT, 'boot_b_uboot.img'), None, None, False, False, chain['boot'].public_key)
    print("VERIFY OK: boot_b_uboot.img verifies against vbmeta_b_min boot chain (testkey)")

    # ---------- 2. LUN4 State B GPT with boot_a successful (fallback to stock Android) ----------
    ent = bytearray(open(os.path.join(OUT, 'l4_ent_b.bin'), 'rb').read())
    nent, esz = 96, 128
    found = {}
    for i in range(nent):
        e = ent[i*esz:(i+1)*esz]
        if e[:16] == bytes(16):
            continue
        nm = e[56:128].decode('utf-16le', 'ignore').split('\x00')[0]
        if nm in ('boot_a', 'boot_b'):
            found[nm] = i
    assert set(found) == {'boot_a', 'boot_b'}, found
    ia, ib = found['boot_a'], found['boot_b']
    print("before: boot_a byte54=0x%02x boot_b byte54=0x%02x" % (ent[ia*esz+54], ent[ib*esz+54]))
    ent[ia*esz+54] = 0x7a   # priority=2, active=0, retries=7, successful=1, unbootable=0
    ent[ib*esz+54] = 0x7f   # priority=3, active=1, retries=7, successful=1, unbootable=0
    print("after : boot_a byte54=0x%02x boot_b byte54=0x%02x" % (ent[ia*esz+54], ent[ib*esz+54]))
    ent = bytes(ent)
    ent_crc = zlib.crc32(ent[:nent*esz]) & 0xffffffff
    open(os.path.join(OUT, 'l4_ent_b2.bin'), 'wb').write(ent)

    for src_name, dst_name in (('l4_hp_b.bin', 'l4_hp_b2.bin'), ('l4_hb_b.bin', 'l4_hb_b2.bin')):
        hdr = bytearray(open(os.path.join(OUT, src_name), 'rb').read())
        hsize = struct.unpack_from('<I', hdr, 12)[0]
        struct.pack_into('<I', hdr, 88, ent_crc)          # partition entries CRC32
        struct.pack_into('<I', hdr, 16, 0)                # header CRC field zeroed for calc
        hcrc = zlib.crc32(hdr[:hsize]) & 0xffffffff
        struct.pack_into('<I', hdr, 16, hcrc)
        # self-check
        chk = bytearray(hdr[:hsize])
        struct.pack_into('<I', chk, 16, 0)
        assert (zlib.crc32(chk) & 0xffffffff) == hcrc
        assert struct.unpack_from('<I', hdr, 88)[0] == ent_crc
        open(os.path.join(OUT, dst_name), 'wb').write(bytes(hdr))
        print("wrote", dst_name, "entries_crc=0x%08x header_crc=0x%08x" % (ent_crc, hcrc))

    print("BUILD COMPLETE")


if __name__ == '__main__':
    main()

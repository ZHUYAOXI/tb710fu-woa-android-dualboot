import os, hashlib, importlib.util

PACK = r"D:\shuaji\mac-iso\extracted\TB710FU-UniXNU-27.3-Windows-RC1"
AVB = os.path.join(PACK, "tools", "avbtool.py")
TESTKEY = r"D:\shuaji\TB710FU-WOA-unlockfree\assets\testkey_rsa4096.pem"
spec = importlib.util.spec_from_file_location("avbtool", AVB)
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
tool = A.Avb()
BK = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"


def parse(p):
    ih = A.ImageHandler(p, read_only=True); ih.read(4); ih.seek(0)
    r = tool._parse_image(ih); ih._image.close(); return r


_, mh, ds, _ = parse(os.path.join(BK, "vbmeta_a.bin"))

# init_boot digest = the debug init_boot currently flashed on slot A
newib = open(r"D:\shuaji\_work\slotarm\init_boot_debug.img", "rb").read()
ibd = [d for d in ds if type(d).__name__ == "AvbHashDescriptor" and d.partition_name == "init_boot"][0]
print("old init", ibd.image_size, ibd.digest.hex()[:16])
ibd.image_size = len(newib)
ibd.digest = hashlib.sha256(ibd.salt + newib).digest()
print("new init", ibd.image_size, ibd.digest.hex()[:16])

# odm hashtree descriptor from freshly-built odm
_, mh2, ds2, _ = parse(r"D:\shuaji\_work\odm\odm_autoslot_vbmeta_new.img")
od = [d for d in ds2 if type(d).__name__ == "AvbHashtreeDescriptor"][0]
print("new odm desc", od.image_size, od.tree_size, od.fec_size, od.root_digest.hex()[:16])

newds = []
for d in ds:
    if type(d).__name__ == "AvbHashtreeDescriptor" and d.partition_name == "odm":
        newds.append(od)
    else:
        newds.append(d)
print("descs", len(newds))

blob = tool._generate_vbmeta_blob(
    algorithm_name="SHA256_RSA4096", key_path=TESTKEY, public_key_metadata_path=None,
    descriptors=newds, chain_partitions_use_ab=None, chain_partitions_do_not_use_ab=None,
    rollback_index=mh.rollback_index, flags=mh.flags,
    rollback_index_location=mh.rollback_index_location,
    props=None, props_from_file=None, kernel_cmdlines=None,
    setup_rootfs_from_kernel=None, ht_desc_to_setup=None,
    include_descriptors_from_image=None, signing_helper=None, signing_helper_with_files=None,
    release_string=None, append_to_release_string=None,
    required_libavb_version_minor=mh.required_libavb_version_minor)
out = r"D:\shuaji\_work\odm\vbmeta_autoslot.img"
open(out, "wb").write(blob + b"\0" * (65536 - len(blob)))
print("len", len(blob)); print("sha", hashlib.sha256(open(out, "rb").read()).hexdigest())
_, m, x, _ = parse(out); print("reparse", len(x))

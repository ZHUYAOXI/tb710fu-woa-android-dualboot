#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild Android vbmeta_a: stock 23 descriptors, init_boot hash updated, signed with testkey."""
import hashlib
import importlib.util
import os

PACK = r'D:\shuaji\mac-iso\extracted\TB710FU-UniXNU-27.3-Windows-RC1'
AVB = os.path.join(PACK, 'tools', 'avbtool.py')
TESTKEY = r'D:\shuaji\TB710FU-WOA-unlockfree\assets\testkey_rsa4096.pem'
BK = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319'
OUT = r'D:\shuaji\_work\slotarm'


def main():
    spec = importlib.util.spec_from_file_location('avbtool', AVB); A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
    tool = A.Avb()

    def parse(path):
        ih = A.ImageHandler(path, read_only=True); ih.read(4); ih.seek(0)
        r = tool._parse_image(ih); ih._image.close(); return r

    _, mh, mdescs, _ = parse(os.path.join(BK, 'vbmeta_a.bin'))
    newdata = open(os.path.join(OUT, 'init_boot_debug.img'), 'rb').read()
    d17 = [d for d in mdescs if type(d).__name__ == 'AvbHashDescriptor' and d.partition_name == 'init_boot'][0]
    print('old image_size', d17.image_size, 'digest', d17.digest.hex()[:16])
    d17.image_size = len(newdata)
    d17.digest = hashlib.sha256(d17.salt + newdata).digest()
    print('new image_size', d17.image_size, 'digest', d17.digest.hex()[:16])
    newdescs = list(mdescs)
    blob = tool._generate_vbmeta_blob(
        algorithm_name='SHA256_RSA4096', key_path=TESTKEY, public_key_metadata_path=None,
        descriptors=newdescs, chain_partitions_use_ab=None, chain_partitions_do_not_use_ab=None,
        rollback_index=mh.rollback_index, flags=mh.flags, rollback_index_location=mh.rollback_index_location,
        props=None, props_from_file=None, kernel_cmdlines=None, setup_rootfs_from_kernel=None,
        ht_desc_to_setup=None, include_descriptors_from_image=None,
        signing_helper=None, signing_helper_with_files=None, release_string=None,
        append_to_release_string=None, required_libavb_version_minor=mh.required_libavb_version_minor)
    print('vbmeta blob len', len(blob))
    if len(blob) > 65536:
        raise SystemExit('too big')
    outp = os.path.join(OUT, 'vbmeta_debug.img')
    open(outp, 'wb').write(blob + b'\0' * (65536 - len(blob)))
    print('wrote', outp, hashlib.sha256(open(outp, 'rb').read()).hexdigest())

    # reparse & list check
    _, mh2, mdesc2, _ = parse(outp)
    print('reparsed descs', len(mdesc2), 'flags', mh2.flags, 'rollback', mh2.rollback_index)
    for d in mdesc2:
        if type(d).__name__ == 'AvbHashDescriptor' and d.partition_name == 'init_boot':
            print(' init_boot now', d.image_size, d.digest.hex()[:16])
    print('OK')


if __name__ == '__main__':
    main()


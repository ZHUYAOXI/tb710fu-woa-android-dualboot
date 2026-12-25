import os, sys, struct, hashlib, shutil, subprocess, gzip, zlib, importlib.util

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
UK = r"D:\shuaji\TB710FU-WOA-unlockfree"
ASSETS = os.path.join(UK, "assets")
AVBTOOL = os.path.join(ASSETS, "avbtool.py")
TESTKEY_PEM = os.path.join(ASSETS, "testkey_rsa4096.pem")
STAGE = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage"

for cand in (r"C:\Program Files\Git\usr\bin", r"C:\Program Files\Git\mingw64\bin",
             r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\usr\bin",
             r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\mingw64\bin"):
    if os.path.isfile(os.path.join(cand, "openssl.exe")):
        os.environ["PATH"] = cand + os.pathsep + os.environ.get("PATH", "")
        break
spec = importlib.util.spec_from_file_location('avbtool', AVBTOOL)
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
tool = A.Avb()

def parse_avb(path):
    ih = A.ImageHandler(path, read_only=True)
    r = tool._parse_image(ih)
    ih._image.close()
    return r

def main():
    shim = open(os.path.join(OUT, 'unixnu_bootshim.bin'), 'rb').read()
    fd = open(os.path.join(WORK, 'unixnu', 'SILICIUM_UEFI.fd'), 'rb').read()
    dtb = open(os.path.join(OUT, 'vendor_boot_b_dtb.bin'), 'rb').read()
    assert len(shim) == 192 and len(fd) == 0x300000
    assert dtb[:4] == b'\xd0\x0d\xfe\xed' and struct.unpack_from('>I', dtb, 4)[0] == len(dtb)
    print("dtb len", len(dtb), "fd", len(fd))
    combined = shim + fd
    gz = gzip.compress(combined, mtime=0)
    kernel = gz + dtb
    print("gzip len", len(gz), "kernel len", len(kernel))
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = d.decompress(kernel)
    assert out == combined and d.eof and d.unused_data == dtb
    print("gzip roundtrip + appended dtb verified")

    base_boot = os.path.join(STAGE, 'boot_a_resign.img')
    PART_SIZE = 100663296
    bb = open(base_boot, 'rb').read()
    _, bh0, bdescs0, _ = parse_avb(base_boot)
    hdesc0 = [x for x in bdescs0 if type(x).__name__ == 'AvbHashDescriptor'][0]
    props0 = [x for x in bdescs0 if type(x).__name__ == 'AvbPropertyDescriptor']
    hdr = bytearray(bb[:4096])
    assert struct.unpack_from('<I', hdr, 40)[0] == 4 and struct.unpack_from('<I', hdr, 1580)[0] == 0
    struct.pack_into('<I', hdr, 8, len(kernel))
    struct.pack_into('<I', hdr, 12, 0)
    hdr[44:44 + 1536] = b'\x00' * 1536
    payload_cap = PART_SIZE - 1024 * 1024
    image = bytes(hdr) + kernel
    image += bytes((-len(image)) % 4096)
    image += bytes((-len(image)) % 4096)
    raw = image + bytes(payload_cap - len(image))
    assert len(raw) == payload_cap

    out_path = os.path.join(OUT, 'unixnu_boot_gz.img')
    shutil.copyfile(base_boot, out_path)
    r = subprocess.run([sys.executable, AVBTOOL, 'erase_footer', '--image', out_path], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert os.path.getsize(out_path) == hdesc0.image_size
    with open(out_path, 'r+b') as f:
        f.seek(0)
        f.write(raw)
    rb_idx = bh0.rollback_index
    args = [sys.executable, AVBTOOL, 'add_hash_footer', '--image', out_path,
            '--partition_size', str(PART_SIZE), '--partition_name', 'boot',
            '--hash_algorithm', 'sha256', '--salt', hdesc0.salt.hex(),
            '--key', TESTKEY_PEM, '--algorithm', 'SHA256_RSA4096',
            '--rollback_index', str(rb_idx), '--rollback_index_location', '3']
    for p in props0:
        val = p.value.decode() if isinstance(p.value, (bytes, bytearray)) else str(p.value)
        args += ['--prop', '%s:%s' % (p.key, val)]
    r = subprocess.run(args, capture_output=True, text=True, env=dict(os.environ))
    assert r.returncode == 0, r.stdout + r.stderr
    assert os.path.getsize(out_path) == PART_SIZE

    _, bh, bds, _ = parse_avb(out_path)
    hd = [x for x in bds if type(x).__name__ == 'AvbHashDescriptor'][0]
    b = open(out_path, 'rb').read()
    assert hashlib.sha256(hd.salt + b[:hd.image_size]).digest() == hd.digest
    footer = b[-64:]
    assert footer[:4] == b'AVBf'
    vboff = struct.unpack_from('>Q', footer, 12)[0]
    vb = b[vboff:vboff + 256 + bh.authentication_data_block_size + bh.auxiliary_data_block_size]
    assert A.verify_vbmeta_signature(bh, vb)
    print("unixnu_boot_gz.img built & verified: kernel=%d sha256=%s" % (len(kernel), hashlib.sha256(b).hexdigest()[:16]))

if __name__ == '__main__':
    main()

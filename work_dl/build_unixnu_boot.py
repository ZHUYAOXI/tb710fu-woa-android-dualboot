import os, sys, struct, hashlib, shutil, subprocess, importlib.util

sys.path.insert(0, r"D:\shuaji\work_dl\pylib")
import keystone
import capstone

WORK = r"D:\shuaji\work_dl"
OUT = os.path.join(WORK, "build")
UK = r"D:\shuaji\TB710FU-WOA-unlockfree"
ASSETS = os.path.join(UK, "assets")
AVBTOOL = os.path.join(ASSETS, "avbtool.py")
TESTKEY_PEM = os.path.join(ASSETS, "testkey_rsa4096.pem")
STAGE = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage"
FD_PATH = os.path.join(WORK, "unixnu", "SILICIUM_UEFI.fd")
FD_SIZE = 0x300000
FD_BASE = 0xA7100000

for cand in (
    r"C:\Program Files\Git\usr\bin",
    r"C:\Program Files\Git\mingw64\bin",
    r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\usr\bin",
    r"C:\Users\zhu\.workbuddy\binaries\PortableGit\versions\1.3.0\mingw64\bin",
):
    if os.path.isfile(os.path.join(cand, "openssl.exe")):
        os.environ["PATH"] = cand + os.pathsep + os.environ.get("PATH", "")
        break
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

# ---------------- Assembler (reused from build_slot_sw.py) ----------------
BASE_ADDR = 0x80000000
ks = keystone.Ks(keystone.KS_ARCH_ARM64, keystone.KS_MODE_LITTLE_ENDIAN)
COND = {'eq': 0, 'ne': 1, 'hs': 2, 'lo': 3, 'mi': 4, 'pl': 5, 'vs': 6, 'vc': 7,
        'hi': 8, 'ls': 9, 'ge': 10, 'lt': 11, 'gt': 12, 'le': 13, 'al': 14}

class Asm:
    def __init__(self):
        self.items = []
        self.labels = {}

    def label(self, name):
        self.items.append(('label', name))

    def ins(self, text):
        self.items.append(('ins', text))

    def b(self, target):
        self.items.append(('b', target))

    def bc(self, cond, target):
        self.items.append(('bc', cond, target))

    def adr(self, reg, target):
        self.items.append(('adr', reg, target))

    def align(self, boundary):
        self.items.append(('align', boundary))

    def data(self, b):
        self.items.append(('data', bytes(b)))

    def pass1(self):
        off = 0
        labels = {}
        for it in self.items:
            k = it[0]
            if k == 'label':
                labels[it[1]] = off
            elif k == 'ins':
                enc, _ = ks.asm(it[1], BASE_ADDR + off)
                if len(enc) != 4:
                    raise ValueError(f"Non-4-byte instruction ({len(enc)}B): {it[1]}")
                off += 4
            elif k in ('b', 'bc', 'adr'):
                off += 4
            elif k == 'align':
                off += (-off) % it[1]
            elif k == 'data':
                off += len(it[1])
        self.labels = labels
        self.total_size = off

    def build(self):
        self.pass1()
        labels = self.labels
        out = bytearray()
        off = 0

        def put32(w):
            nonlocal off
            out.extend(struct.pack('<I', w))
            off += 4

        for it in self.items:
            k = it[0]
            if k == 'label':
                assert labels[it[1]] == off
            elif k == 'ins':
                enc, _ = ks.asm(it[1], BASE_ADDR + off)
                assert len(enc) == 4, it[1]
                out.extend(enc)
                off += 4
            elif k == 'b':
                d = labels[it[1]] - off
                assert d % 4 == 0 and -(1 << 27) <= d < (1 << 27)
                put32(0x14000000 | ((d >> 2) & 0x3ffffff))
            elif k == 'bc':
                d = labels[it[2]] - off
                assert d % 4 == 0 and -(1 << 20) <= d < (1 << 20)
                put32(0x54000000 | (((d >> 2) & 0x7ffff) << 5) | COND[it[1]])
            elif k == 'adr':
                rnum = it[1]
                d = labels[it[2]] - off
                assert -(1 << 20) <= d < (1 << 20)
                immlo = d & 3
                immhi = (d >> 2) & 0x7ffff
                put32(0x10000000 | (immlo << 29) | (immhi << 5) | rnum)
            elif k == 'align':
                pad = (-off) % it[1]
                out.extend(b'\x00' * pad)
                off += pad
            elif k == 'data':
                out.extend(it[1])
                off += len(it[1])
        assert len(out) == self.total_size
        return bytes(out)


def build_bootshim():
    """Replicates bootshim_BootShim.S layout: 64B ARM64 Image header + code, _Payload aligned 16 -> 192 bytes."""
    a = Asm()
    a.label('_Head')
    a.adr(1, '_Payload')          # x1 = payload address (right after shim)
    a.b('_Start')
    # ARM64 Image header placed right after the 8-byte head
    a.data(struct.pack('<Q', FD_BASE))            # +8  text_offset
    a.data(struct.pack('<Q', FD_SIZE + 192))      # +16 image_size = FD_SIZE + shim(192)
    a.data(struct.pack('<Q', 0))                  # +24 flags
    a.data(struct.pack('<Q', 0))                  # +32 reserved
    a.data(struct.pack('<Q', 0))                  # +40 reserved
    a.data(struct.pack('<Q', 0))                  # +48 reserved
    a.data(b'ARM\x64')                            # +56 magic
    a.data(struct.pack('<I', 0))                  # +60 reserved -> offset 64
    a.label('_Start')
    a.ins('mov x4, x1')
    a.ins('movz x5, #0xa710, lsl #16')            # FD_BASE
    a.ins('cmp x4, x5')
    a.bc('eq', '_Entry')
    a.ins('movz x6, #0x30, lsl #16')              # FD_SIZE
    a.label('_CopyLoop')
    a.ins('ldp x2, x3, [x4], #16')
    a.ins('stp x2, x3, [x5], #16')
    a.ins('subs x6, x6, #16')
    a.bc('ne', '_CopyLoop')
    a.ins('movz x5, #0xa710, lsl #16')
    a.label('_Entry')
    a.ins('dsb sy')
    a.ins('mrs x9, ctr_el0')
    a.ins('ubfx x9, x9, #16, #4')
    a.ins('mov x10, #4')
    a.ins('lsl x9, x10, x9')
    a.ins('sub x10, x9, #1')
    a.ins('bic x8, x5, x10')
    a.ins('movz x7, #0x30, lsl #16')
    a.ins('add x7, x5, x7')
    a.label('_CleanLoop')
    a.ins('dc cvac, x8')
    a.ins('add x8, x8, x9')
    a.ins('cmp x8, x7')
    a.bc('lo', '_CleanLoop')
    a.ins('dsb sy')
    a.ins('ic iallu')
    a.ins('dsb sy')
    a.ins('isb')
    a.ins('br x5')
    a.label('_Dead')
    a.b('_Dead')
    a.align(16)
    a.label('_Payload')
    code = a.build()
    assert len(code) == 192, f"shim length {len(code)} != 192; labels={a.labels}"
    return code


def main():
    fd = open(FD_PATH, 'rb').read()
    assert len(fd) == FD_SIZE, len(fd)
    print("FD sha256:", hashlib.sha256(fd).hexdigest())

    shim = build_bootshim()
    assert shim[8:16] == struct.pack('<Q', FD_BASE)
    assert shim[16:24] == struct.pack('<Q', FD_SIZE + 192)
    assert shim[56:60] == b'ARM\x64'
    print("shim built: %d bytes, text_offset=0x%x image_size=0x%x" % (
        len(shim), struct.unpack_from('<Q', shim, 8)[0], struct.unpack_from('<Q', shim, 16)[0]))
    # disassemble check first instructions
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    dis = list(md.disasm(shim[0:8] + shim[64:], 0))
    print("first insns:", [(i.mnemonic, i.op_str) for i in dis[:6]])
    open(os.path.join(OUT, 'unixnu_bootshim.bin'), 'wb').write(shim)

    payload = shim + fd
    print("payload (shim+FD) size:", len(payload))

    # ---- build v4 boot image from boot_a_resign.img template ----
    base_boot = os.path.join(STAGE, "boot_a_resign.img")
    PART_SIZE = 100663296
    bb = open(base_boot, "rb").read()
    assert len(bb) == PART_SIZE and bb[:8] == b"ANDROID!"
    _, bh0, bdescs0, _ = parse_avb(base_boot)
    hdesc0 = [x for x in bdescs0 if type(x).__name__ == "AvbHashDescriptor"][0]
    props0 = [x for x in bdescs0 if type(x).__name__ == "AvbPropertyDescriptor"]

    hdr = bytearray(bb[:4096])
    struct.pack_into("<I", hdr, 8, len(payload))   # kernel_size
    struct.pack_into("<I", hdr, 12, 0)             # ramdisk_size = 0
    hdr[44:44 + 1536] = b"\x00" * 1536             # clear cmdline

    payload_cap = PART_SIZE - 1024 * 1024
    raw = bytes(hdr) + payload
    assert len(raw) <= payload_cap
    raw += b"\x00" * (payload_cap - len(raw))

    boot_out = os.path.join(OUT, "unixnu_boot_b.img")
    shutil.copyfile(base_boot, boot_out)
    r = subprocess.run([sys.executable, AVBTOOL, "erase_footer", "--image", boot_out], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert os.path.getsize(boot_out) == hdesc0.image_size, (os.path.getsize(boot_out), hdesc0.image_size)
    with open(boot_out, "r+b") as f:
        f.seek(0)
        f.write(raw)

    rb_idx = bh0.rollback_index
    rb_loc = 3
    assert rb_loc == bh0.rollback_index_location
    print(f"signing unixnu boot_b: rollback_index={rb_idx}, location={rb_loc}, props={len(props0)}")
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

    # verify footer: signature, key == testkey, digest, rollback
    _, bh, bdescs, _ = parse_avb(boot_out)
    assert bh.rollback_index == rb_idx and bh.rollback_index_location == 3
    hd = [x for x in bdescs if type(x).__name__ == "AvbHashDescriptor"][0]
    img_bytes = open(boot_out, "rb").read()[:hd.image_size]
    calc = hashlib.sha256(hd.salt + img_bytes).digest()
    assert calc == hd.digest, "hash descriptor mismatch"
    # full signature verification as ABL does for chain partition
    b_all = open(boot_out, 'rb').read()
    off = bh0.__class__ and 0  # placeholder
    # locate AVB footer
    footer = b_all[-64:]
    assert footer[:4] == b'AVBf', footer[:4]
    vbmeta_off = struct.unpack_from('>Q', footer, 12)[0]
    vb = b_all[vbmeta_off:vbmeta_off + 256 + bh.authentication_data_block_size + bh.auxiliary_data_block_size]
    assert A.verify_vbmeta_signature(bh, vb), "vbmeta signature invalid"
    aux = 256 + bh.authentication_data_block_size
    pk = vb[aux + bh.public_key_offset: aux + bh.public_key_offset + bh.public_key_size]
    tk = open(os.path.join(ASSETS, "testkey_rsa4096.bin"), 'rb').read()
    assert pk == tk, "embedded public key != testkey"
    assert hd.image_size == 99614720, hd.image_size  # payload region (PART_SIZE - 1MiB), zero-padded
    print("unixnu_boot_b.img built & verified OK (testkey sig, hash, rollback=%d, rloc=%d)" % (bh.rollback_index, bh.rollback_index_location))
    print("sha256:", hashlib.sha256(b_all).hexdigest())


if __name__ == '__main__':
    main()

import os, sys, struct

sys.path.insert(0, r"D:\shuaji\work_dl\pylib")
import keystone
import capstone

BASE_ADDR = 0x980100000
OUT_DIR = r"D:\shuaji\work_dl\build"
WORK = r"D:\shuaji\work_dl"

ks = keystone.Ks(keystone.KS_ARCH_ARM64, keystone.KS_MODE_LITTLE_ENDIAN)
md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)

# U-Boot link offsets (link addr = 0x80000000 + off; runtime = link addr + delta)
L_BL_GET_DEV = 0x3d50c
L_BLK_DREAD  = 0x3dd04
L_BLK_DWRITE = 0x3dd0c
L_UCLASS_GET = 0x458f0
L_QUERY_ATTR = 0x6ad48
L_PRINTF     = 0xb4ce8
L_DO_RESET   = 0x50934

COND = {'eq': 0, 'ne': 1, 'hs': 2, 'lo': 3, 'mi': 4, 'pl': 5, 'vs': 6, 'vc': 7,
        'hi': 8, 'ls': 9, 'ge': 10, 'lt': 11, 'gt': 12, 'le': 13, 'al': 14}

class Asm:
    def __init__(self):
        self.items = []
        self.labels = {}
        self._uniq = 0

    def ulabel(self, prefix):
        self._uniq += 1
        return f"{prefix}_{self._uniq}"

    def label(self, name):
        self.items.append(('label', name))

    def ins(self, text):
        self.items.append(('ins', text))

    def b(self, target):
        self.items.append(('b', target))

    def bc(self, cond, target):
        self.items.append(('bc', cond, target))

    def cbz(self, reg, target):
        self.items.append(('cb', reg, False, target))

    def cbnz(self, reg, target):
        self.items.append(('cb', reg, True, target))

    def adr(self, reg, target):
        self.items.append(('adr', reg, target))

    def align(self, boundary):
        self.items.append(('align', boundary))

    def data(self, b):
        self.items.append(('data', bytes(b)))

    def data_cstr(self, label, s):
        self.label(label)
        b = s.encode('ascii') + b'\x00'
        b += b'\x00' * ((8 - len(b) % 8) % 8)
        self.data(b)

    def mov_imm64(self, reg_num, val):
        assert 0 <= val < (1 << 64)
        self.ins(f"movz x{reg_num}, #{hex(val & 0xffff)}")
        for shift in (16, 32, 48):
            chunk = (val >> shift) & 0xffff
            if chunk:
                self.ins(f"movk x{reg_num}, #{hex(chunk)}, lsl #{shift}")

    def mov_imm32(self, reg_num, val):
        assert 0 <= val < (1 << 32)
        self.ins(f"movz x{reg_num}, #{hex(val & 0xffff)}")
        hi = (val >> 16) & 0xffff
        if hi:
            self.ins(f"movk x{reg_num}, #{hex(hi)}, lsl #16")

    def call(self, link_off):
        self.mov_imm32(8, 0x80000000 + link_off)
        self.ins("add x8, x8, x20")
        self.ins("blr x8")

    def printf_str(self, label, w1_val=None):
        if w1_val is not None:
            self.ins(f"mov x1, #{w1_val}")
        self.adr(0, label)
        self.call(L_PRINTF)

    def pass1(self):
        off = 0
        labels = {}
        for it in self.items:
            k = it[0]
            if k == 'label':
                labels[it[1]] = off
            elif k == 'ins':
                try:
                    enc, _ = ks.asm(it[1], BASE_ADDR + off)
                except Exception as e:
                    raise ValueError(f"Keystone failed on '{it[1]}' at off {hex(off)}: {e}")
                if len(enc) != 4:
                    raise ValueError(f"Non-4-byte instruction ({len(enc)}B): {it[1]}")
                off += 4
            elif k in ('b', 'bc', 'cb', 'adr'):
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
            elif k == 'cb':
                is_w = it[1].startswith('w')
                rnum = int(it[1][1:])
                nonz = it[2]
                d = labels[it[3]] - off
                assert d % 4 == 0 and -(1 << 18) <= d < (1 << 18)
                if is_w:
                    base_w = 0x35000000 if nonz else 0x34000000
                else:
                    base_w = 0xb5000000 if nonz else 0xb4000000
                put32(base_w | (((d >> 2) & 0x7ffff) << 5) | rnum)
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

# ---------------- Layout constants (verified from live GPT) ----------------
LUN4_ALT_LBA = 0xfffff
LUN4_TOTAL   = 1048576
LUN4_BENT    = 1048571
LUN4_BHDR    = 1048575

LUN0_ALT_LBA = 0x3a8bfff
LUN0_TOTAL   = 61390848
LUN0_BENT    = 61390843
LUN0_BHDR    = 61390847
MISC_LBA     = 9096
MISC_BLKS    = 256

SP_UDEV = 0x100
SP_VAL  = 0x108
SP_HDR  = 0x1000
SP_ZERO = 0x2000

# GPT signatures: "EFI PART" bytes -> 8-byte LE integer
EFI_SIG_INT = int.from_bytes(b"EFI PART", 'little')

a = Asm()

# Data placeholders for offsets in pointer table: we fill binary via label positions post-build
# Table format: 6 u32 offsets from bin_start to each blob
# tbl A: l4_ent_a, l4_hp_a, l4_hb_a, l0_ent_a, l0_hp_a, l0_hb_a
# tbl B: l4_ent_b, l4_hp_b, l4_hb_b, l0_ent_b, l0_hp_b, l0_hb_b

def emit_find_lun(prefix, want_lba_total, want_alt_lba, out_desc_reg):
    """Inline loop over SCSI devnum 0..7; find GPT LUN matching total blocks & alt_lba & blksz=4096 & 'EFI PART'."""
    lbl_next = a.ulabel(prefix + "_next")
    lbl_loop = a.ulabel(prefix + "_loop")
    lbl_done = a.ulabel(prefix + "_done")
    a.ins(f"mov x27, #0")
    a.label(lbl_loop)
    a.ins("mov w0, #0x70")      # UCLASS_SCSI
    a.ins("mov w1, w27")
    a.call(L_BL_GET_DEV)
    a.cbz("x0", lbl_next)
    a.ins("ldrb w9, [x0, #0xc]") # desc->type
    a.ins("cmp w9, #0xff")
    a.bc("eq", lbl_next)
    # save candidate desc in x28 (callee-saved across blk_dread)
    a.ins("mov x28, x0")
    a.ins("ldr x9, [x28, #0x18]") # desc->lba (total blocks)
    a.mov_imm64(10, want_lba_total)
    a.ins("cmp x9, x10")
    a.bc("ne", lbl_next)
    a.ins("ldr x9, [x28, #0x20]") # blksz
    a.ins("cmp x9, #4096")
    a.bc("ne", lbl_next)
    # blk_dread(desc, 1, 1, hdr)
    a.ins("mov x0, x28")
    a.ins("mov x1, #1")
    a.ins("mov x2, #1")
    a.ins(f"add x3, sp, #{SP_HDR}")
    a.call(L_BLK_DREAD)
    a.ins("cmp x0, #1")
    a.bc("ne", lbl_next)
    # signature 'EFI PART'
    a.ins(f"ldr x9, [sp, #{SP_HDR}]")
    a.mov_imm64(10, EFI_SIG_INT)
    a.ins("cmp x9, x10")
    a.bc("ne", lbl_next)
    # AlternateLBA at hdr+32
    a.ins(f"ldr x9, [sp, #{SP_HDR+32}]")
    a.mov_imm64(10, want_alt_lba)
    a.ins("cmp x9, x10")
    a.bc("ne", lbl_next)
    a.ins(f"mov {out_desc_reg}, x28")
    a.b(lbl_done)
    a.label(lbl_next)
    a.ins("add x27, x27, #1")
    a.ins("cmp x27, #8")
    a.bc("lt", lbl_loop)
    a.ins(f"mov {out_desc_reg}, #0")
    a.label(lbl_done)

def load_blob_ptr(k, dst_reg=3):
    # x19 = runtime pointer to selected u32 offset table; x29-based frame untouched
    # Use caller-saved x9/x10 and place result into dst_reg
    a.ins(f"ldr w9, [x19, #{k*4}]")
    a.adr(10, "bin_start")
    a.ins(f"add x{dst_reg}, x9, x10")

# =====================================================================
# Code entry
# =====================================================================
a.label("bin_start")
# Prologue: stp pre-index pushes 16B (old fp at [sp], old lr at [sp,#8]); x29 = frame top marker
a.ins("stp x29, x30, [sp, #-0x10]!")
a.ins("mov x29, sp")
a.mov_imm64(9, 0x14000)
a.ins("sub sp, x29, x9")     # sp = x29 - 0x14000 (64-aligned since x29 16-aligned and 0x14000 is 64-multiple)
# Save x19..x28 in bottom of local area [sp, #0..0x4F] (all buffers use x29+>=0x100 -> >= sp+0x14100, no overlap)
a.ins("stp x19, x20, [sp, #0x00]")
a.ins("stp x21, x22, [sp, #0x10]")
a.ins("stp x23, x24, [sp, #0x20]")
a.ins("stp x25, x26, [sp, #0x30]")
a.ins("stp x27, x28, [sp, #0x40]")

# Compute delta = entry_lr - 0x80014d50 into x20 (immutable)
a.ins("ldr x9, [x29, #0x08]")
a.mov_imm64(10, 0x80014d50)
a.ins("sub x20, x9, x10")

# Parse extra arg: [x1, #8] (argv[2] for 'go <addr> <arg>')
lbl_parse_done = a.ulabel("parse_done")
a.ins("mov x9, #0")
a.cbz("x1", lbl_parse_done)
a.ins("ldr x10, [x1, #8]")
a.cbz("x10", lbl_parse_done)
a.ins("ldrb w9, [x10]")
a.label(lbl_parse_done)
a.ins("cmp w9, #0x31")
a.bc("eq", "mode_is_1")
a.ins("cmp w9, #0x32")
a.bc("eq", "mode_is_2")
a.b("do_diag")

a.label("mode_is_1")
a.ins("mov x21, #1")
a.ins("mov x22, #1")
a.b("do_switch")

a.label("mode_is_2")
a.ins("mov x21, #2")
a.ins("mov x22, #2")
a.b("do_switch")

# =====================================================================
# Mode 0: Read-only diagnostics
# =====================================================================
a.label("do_diag")
a.adr(0, "msg_diag")
a.call(L_PRINTF)
a.adr(0, "msg_diag_delta")
a.ins("mov x1, x20")
a.ins("ldr x2, [x29, #0x08]")
a.call(L_PRINTF)

# Read bBootLunEn
a.ins(f"add x2, sp, #{SP_UDEV}")
a.ins("str xzr, [x2]")
a.ins("mov w0, #0x82")
a.ins("mov w1, #0")
a.call(L_UCLASS_GET)
lbl_diag_ufs_fail = a.ulabel("diag_ufs_fail")
a.cbz("w0", "diag_ufs_got_dev")
a.b(lbl_diag_ufs_fail)

a.label("diag_ufs_got_dev")
a.ins(f"ldr x9, [sp, #{SP_UDEV}]")
a.cbz("x9", lbl_diag_ufs_fail)
a.ins("ldr x25, [x9, #0x48]")  # hba = udev->uclass_priv
a.cbz("x25", lbl_diag_ufs_fail)
a.ins("str wzr, [sp, #" + str(SP_VAL) + "]")
a.ins("mov x0, x25")
a.ins("mov w1, #3")           # READ_ATTR
a.ins("mov w2, #0")           # bBootLunEn idn
a.ins("mov w3, #0")
a.ins("mov w4, #0")
a.ins(f"add x5, sp, #{SP_VAL}")
a.call(L_QUERY_ATTR)
lbl_diag_q_fail = a.ulabel("diag_q_fail")
a.cbz("w0", "diag_q_ok")
a.ins("mov x1, x0")  # error code (sign extend w0 to x1 via sxtw)
a.ins("sxtw x1, w0")
a.adr(0, "msg_diag_qerr")
a.call(L_PRINTF)
a.b("diag_scan")
a.label(lbl_diag_ufs_fail)
a.adr(0, "msg_diag_ufserr")
a.call(L_PRINTF)
a.b("diag_scan")
a.label("diag_q_ok")
a.ins(f"ldr w1, [sp, #{SP_VAL}]")
a.ins("and x1, x1, #0xff")
a.adr(0, "msg_diag_blun")
a.call(L_PRINTF)

a.label("diag_scan")
# Loop devnum 0..7, print desc info and test blk_dread LBA1 signature on each valid desc
a.ins("mov x27, #0")
lbl_dloop = a.ulabel("diag_loop")
lbl_dnext = a.ulabel("diag_next")
a.label(lbl_dloop)
a.ins("mov w0, #0x70")
a.ins("mov w1, w27")
a.call(L_BL_GET_DEV)
a.cbz("x0", lbl_dnext)
a.ins("ldrb w9, [x0, #0xc]")
a.ins("cmp w9, #0xff")
a.bc("eq", lbl_dnext)
a.ins("mov x28, x0")
# read LBA 1 (1 block) to check if GPT
a.ins("mov x0, x28")
a.ins("mov x1, #1")
a.ins("mov x2, #1")
a.ins(f"add x3, sp, #{SP_HDR}")
a.call(L_BLK_DREAD)
# store is_gpt flag in x26
a.ins("cmp x0, #1")
a.ins("cset w26, eq")
lbl_notgpt = a.ulabel("diag_notgpt")
a.cbz("w26", lbl_notgpt)
a.ins(f"ldr x9, [sp, #{SP_HDR}]")
a.mov_imm64(10, EFI_SIG_INT)
a.ins("cmp x9, x10")
a.ins("cset w26, eq")
a.label(lbl_notgpt)
a.adr(0, "msg_diag_dev")
a.ins("mov x1, x27")
a.ins("ldr x2, [x28, #0x18]")
a.ins("ldr x3, [x28, #0x20]")
a.ins("ldrb w4, [x28, #0xa]")
a.ins("mov x5, x26")
a.call(L_PRINTF)
a.label(lbl_dnext)
a.ins("add x27, x27, #1")
a.ins("cmp x27, #8")
a.bc("lt", lbl_dloop)

a.adr(0, "msg_diag_done")
a.call(L_PRINTF)
a.ins("mov x9, #0")
a.b("epilogue")

# =====================================================================
# Switch mode (state A/LUN1 or state B/LUN2)
# =====================================================================
a.label("do_switch")
a.adr(0, "msg_sw_start")
a.ins("mov x1, x21")
a.call(L_PRINTF)

emit_find_lun("findl4", LUN4_TOTAL, LUN4_ALT_LBA, "x23")
lbl_fail10 = "sw_fail_10"
a.cbz("x23", lbl_fail10)

emit_find_lun("findl0", LUN0_TOTAL, LUN0_ALT_LBA, "x24")
lbl_fail11 = "sw_fail_11"
a.cbz("x24", lbl_fail11)

# Select blob offset table pointer into x19
lbl_sel_b = a.ulabel("sel_b")
lbl_sel_done = a.ulabel("sel_done")
a.ins("cmp x22, #1")
a.bc("ne", lbl_sel_b)
a.adr(19, "tbl_a")
a.b(lbl_sel_done)
a.label(lbl_sel_b)
a.adr(19, "tbl_b")
a.label(lbl_sel_done)

def emit_write(desc_reg, lba_val, cnt_val, blob_idx, step_no):
    a.ins(f"mov w26, #{step_no}")
    a.ins(f"mov x0, {desc_reg}")
    a.mov_imm64(1, lba_val)
    a.ins(f"mov x2, #{cnt_val}")
    load_blob_ptr(blob_idx, 3)
    a.call(L_BLK_DWRITE)
    lbl_ok = a.ulabel(f"wr_ok_{step_no}")
    a.ins(f"cmp x0, #{cnt_val}")
    a.bc("eq", lbl_ok)
    a.b("fail_common")
    a.label(lbl_ok)

# LUN4 writes: entries first, then headers
emit_write("x23", 2, 3, 0, 20)
emit_write("x23", LUN4_BENT, 3, 0, 21)
emit_write("x23", 1, 1, 1, 22)
emit_write("x23", LUN4_BHDR, 1, 2, 23)
# LUN0 writes: entries first, then headers
emit_write("x24", 2, 1, 3, 24)
emit_write("x24", LUN0_BENT, 1, 3, 25)
emit_write("x24", 1, 1, 4, 26)
emit_write("x24", LUN0_BHDR, 1, 5, 27)

# Zero misc (256 sectors = 16 * 16 sectors)
a.ins("mov w26, #28")
a.ins("movi v0.16b, #0")
a.ins(f"add x9, sp, #{SP_ZERO}")
a.ins("mov x10, #4096")
lbl_zloop = a.ulabel("zloop")
a.label(lbl_zloop)
a.ins("str q0, [x9], #16")
a.ins("subs x10, x10, #1")
a.bc("ne", lbl_zloop)

a.ins("mov x27, #0")
lbl_mloop = a.ulabel("mloop")
a.label(lbl_mloop)
a.ins("mov w26, #29")
a.ins("mov x0, x24")
a.ins("mov x1, x27")
a.ins("lsl x1, x1, #4")
a.mov_imm64(9, MISC_LBA)
a.ins("add x1, x1, x9")
a.ins("mov x2, #16")
a.ins(f"add x3, sp, #{SP_ZERO}")
a.call(L_BLK_DWRITE)
lbl_m_ok = a.ulabel("m_ok")
a.ins("cmp x0, #16")
a.bc("eq", lbl_m_ok)
a.b("fail_common")
a.label(lbl_m_ok)
a.ins("add x27, x27, #1")
a.ins("cmp x27, #16")
a.bc("lt", lbl_mloop)

# Set bBootLunEn via UFS Query Request
lbl_ufs_fail = "sw_fail_40"
a.ins("mov w26, #40")
a.ins(f"add x2, sp, #{SP_UDEV}")
a.ins("str xzr, [x2]")
a.ins("mov w0, #0x82")
a.ins("mov w1, #0")
a.call(L_UCLASS_GET)
a.cbz("w0", "sw_ufs_dev_ok")
a.b(lbl_ufs_fail)
a.label("sw_ufs_dev_ok")
a.ins(f"ldr x9, [sp, #{SP_UDEV}]")
a.cbz("x9", lbl_ufs_fail)
a.ins("ldr x25, [x9, #0x48]")
a.cbz("x25", lbl_ufs_fail)

# WRITE_ATTR opcode=4, idn=0 (bBootLunEn)
a.ins("mov w26, #41")
a.ins("str w21, [sp, #" + str(SP_VAL) + "]")
a.ins("mov x0, x25")
a.ins("mov w1, #4")
a.ins("mov w2, #0")
a.ins("mov w3, #0")
a.ins("mov w4, #0")
a.ins(f"add x5, sp, #{SP_VAL}")
a.call(L_QUERY_ATTR)
a.cbz("w0", "sw_ufs_wr_ok")
a.b("sw_fail_42")
a.label("sw_ufs_wr_ok")

# READ_ATTR opcode=3, idn=0 to verify
a.ins("mov w26, #43")
a.ins("str wzr, [sp, #" + str(SP_VAL) + "]")
a.ins("mov x0, x25")
a.ins("mov w1, #3")
a.ins("mov w2, #0")
a.ins("mov w3, #0")
a.ins("mov w4, #0")
a.ins(f"add x5, sp, #{SP_VAL}")
a.call(L_QUERY_ATTR)
a.cbz("w0", "sw_ufs_rd_ok")
a.b("sw_fail_44")
a.label("sw_ufs_rd_ok")
a.ins(f"ldr w9, [sp, #{SP_VAL}]")
a.ins("and w9, w9, #0xff")
a.ins("cmp w9, w21")
a.bc("eq", "sw_lun_verified")
a.b("sw_fail_45")

a.label("sw_lun_verified")
a.adr(0, "msg_sw_verified")
a.ins("mov x1, x21")
a.call(L_PRINTF)

# do_reset(cmdtp=0, flag=0, argc=1, argv=stack)
a.ins("mov x0, #0")
a.ins("mov w1, #0")
a.ins("mov w2, #1")
a.ins("mov x3, x29")
a.call(L_DO_RESET)
# If do_reset returns, treat as failure (it returned -95)
a.ins("mov w26, #50")
a.b("fail_common")

# Failure labels
a.label("sw_fail_40")
a.ins("mov w26, #40")
a.b("fail_common")
a.label("sw_fail_10")
a.ins("mov w26, #10")
a.b("fail_common")
a.label("sw_fail_11")
a.ins("mov w26, #11")
a.b("fail_common")
a.label("sw_fail_42")
a.ins("mov w26, #42")
a.b("fail_common")
a.label("sw_fail_44")
a.ins("mov w26, #44")
a.b("fail_common")
a.label("sw_fail_45")
a.ins("mov w26, #45")

a.label("fail_common")
a.adr(0, "msg_fail")
a.ins("mov x1, x26")
a.call(L_PRINTF)
a.ins("mov x9, #-1")
a.b("epilogue")

# Epilogue: restores all saved regs from [sp, #0..0x4F], then pops x29/lr restoring exact caller sp
a.label("epilogue")
a.ins("ldp x19, x20, [sp, #0x00]")
a.ins("ldp x21, x22, [sp, #0x10]")
a.ins("ldp x23, x24, [sp, #0x20]")
a.ins("ldp x25, x26, [sp, #0x30]")
a.ins("ldp x27, x28, [sp, #0x40]")
a.ins("mov x0, x9")
a.ins("mov sp, x29")
a.ins("ldp x29, x30, [sp], #0x10")
a.ins("ret")

# ---------------- Strings ----------------
a.align(16)
a.data_cstr("msg_diag", "slot_sw: [DIAG] read-only mode, no writes, no reset.\n")
a.data_cstr("msg_diag_args", "slot_sw: extra info placeholder\n")
a.data_cstr("msg_diag_delta", "slot_sw: delta=%lx entry_lr=%lx\n")
a.data_cstr("msg_diag_blun", "slot_sw: current bBootLunEn = %u\n")
a.data_cstr("msg_diag_qerr", "slot_sw: query bBootLunEn failed ret=%d\n")
a.data_cstr("msg_diag_ufserr", "slot_sw: cannot get UFS hba (uclass_get_device failed)\n")
a.data_cstr("msg_diag_dev", "slot_sw: scsi %u desc_lba=%lu blksz=%lu lun_byte=%u is_gpt=%u\n")
a.data_cstr("msg_diag_done", "slot_sw: [DIAG] done OK.\n")
a.data_cstr("msg_sw_start", "slot_sw: switching to target LUN=%u ...\n")
a.data_cstr("msg_sw_verified", "slot_sw: GPT+misc+bBootLunEn verified OK (LUN=%u), resetting...\n")
a.data_cstr("msg_fail", "slot_sw: FAILED at step %u, NOT resetting (still in U-Boot)!\n")

# ---------------- Embedded GPT blobs ----------------
def rd(name):
    return open(os.path.join(OUT_DIR, name), 'rb').read()

for lbl, fn, sz in [
    ("b_l4_ent_a", "l4_ent_a.bin", 12288), ("b_l4_hp_a", "l4_hp_a.bin", 4096), ("b_l4_hb_a", "l4_hb_a.bin", 4096),
    ("b_l0_ent_a", "l0_ent_a.bin", 4096), ("b_l0_hp_a", "l0_hp_a.bin", 4096), ("b_l0_hb_a", "l0_hb_a.bin", 4096),
    ("b_l4_ent_b", "l4_ent_b.bin", 12288), ("b_l4_hp_b", "l4_hp_b.bin", 4096), ("b_l4_hb_b", "l4_hb_b.bin", 4096),
    ("b_l0_ent_b", "l0_ent_b.bin", 4096), ("b_l0_hp_b", "l0_hp_b.bin", 4096), ("b_l0_hb_b", "l0_hb_b.bin", 4096),
]:
    a.align(16)
    data = rd(fn)
    assert len(data) == sz, (fn, len(data), sz)
    a.label(lbl)
    a.data(data)

a.align(16)
a.label("tbl_a")
# fill u32 offsets from bin_start after pass1
tbl_a_offsets = [
    ("b_l4_ent_a"), ("b_l4_hp_a"), ("b_l4_hb_a"),
    ("b_l0_ent_a"), ("b_l0_hp_a"), ("b_l0_hb_a"),
]
tbl_b_offsets = [
    ("b_l4_ent_b"), ("b_l4_hp_b"), ("b_l4_hb_b"),
    ("b_l0_ent_b"), ("b_l0_hp_b"), ("b_l0_hb_b"),
]
# Reserve 24 bytes each with placeholders then patch after build
a.data(b'\x00' * 24)
a.label("tbl_b")
a.data(b'\x00' * 24)

bin_bytes = bytearray(a.build())
for tbl_lbl, keys in (("tbl_a", tbl_a_offsets), ("tbl_b", tbl_b_offsets)):
    pos = a.labels[tbl_lbl]
    for i, blbl in enumerate(keys):
        off_from_start = a.labels[blbl]  # bin_start is label at offset 0
        struct.pack_into('<I', bin_bytes, pos + i*4, off_from_start)

assert a.labels["bin_start"] == 0

# Capstone disassembly verification of all branch instructions in code section
code_end = a.labels["msg_diag"]
code = bytes(bin_bytes[:code_end])
insns = list(md.disasm(code, BASE_ADDR))
assert len(insns) * 4 == len(code), f"disassembly length mismatch: {len(insns)*4} vs {len(code)}"
bad = []
branch_count = 0
for ins in insns:
    if ins.mnemonic.startswith('b') or ins.mnemonic in ('cbz', 'cbnz'):
        branch_count += 1
        if '#' in ins.op_str:
            tgt_s = ins.op_str.split('#')[1].split(',')[0]
            try:
                tgt = int(tgt_s, 16)
            except ValueError:
                bad.append((hex(ins.address), ins.mnemonic, ins.op_str, 'unparsed'))
                continue
            if not (BASE_ADDR <= tgt <= BASE_ADDR + code_end):
                bad.append((hex(ins.address), ins.mnemonic, ins.op_str, 'out of code range'))
assert not bad, f"bad branches: {bad[:10]}"

out_path = os.path.join(OUT_DIR, "slot_sw.bin")
open(out_path, "wb").write(bin_bytes)
print(f"Built {out_path}: {len(bin_bytes)} bytes, code section={code_end} bytes, verified {branch_count} PC-relative branches, 0 out-of-range.")
print("Labels check: code_end =", hex(code_end), "epilogue at", hex(a.labels['epilogue']))

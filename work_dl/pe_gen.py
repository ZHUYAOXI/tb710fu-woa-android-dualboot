import struct, re, sys
sys.path.insert(0, r'D:\shuaji\work_dl\pylib')
sys.path.insert(0, r'D:\shuaji\work_dl')
import capstone
from abl_deep import build_all_xrefs, ptr_refs

class GenPE:
    def __init__(self, path):
        self.path = path
        self.b = open(path, 'rb').read()
        lfanew = struct.unpack_from('<I', self.b, 0x3c)[0]
        nsec = struct.unpack_from('<H', self.b, lfanew + 6)[0]
        optsz = struct.unpack_from('<H', self.b, lfanew + 20)[0]
        opt = lfanew + 24
        magic = struct.unpack_from('<H', self.b, opt)[0]
        self.imagebase = struct.unpack_from('<Q', self.b, opt + 24)[0] if magic == 0x20b else struct.unpack_from('<I', self.b, opt + 28)[0]
        self.entry = struct.unpack_from('<I', self.b, opt + 16)[0] + self.imagebase
        self.sizeofimage = struct.unpack_from('<I', self.b, opt + 56)[0]
        self.sections = []
        sb = opt + optsz
        for i in range(nsec):
            o = sb + i * 40
            sname = self.b[o:o+8].rstrip(b'\x00').decode()
            vsz, va, rsz, rptr = struct.unpack_from('<IIII', self.b, o + 8)
            self.sections.append((sname, va, vsz, rptr, rsz))
        self.img = bytearray(max(self.sizeofimage, max(s[1]+s[2] for s in self.sections)))
        for sname, va, vsz, rptr, rsz in self.sections:
            self.img[va:va+rsz] = self.b[rptr:rptr+rsz]
        self.md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
        self.md.detail = True
        self.strings = {}
        for sname, va, vsz, rptr, rsz in self.sections:
            seg = self.b[rptr:rptr+rsz]
            for m in re.finditer(rb'[\x20-\x7e]{3,}\x00', seg):
                self.strings[va + m.start()] = m.group()[:-1].decode()
            for m in re.finditer(rb'(?:[\x20-\x7e]\x00){2,}\x00\x00', seg):
                # ensure 2-byte aligned VA
                va_u = (va + m.start()) & ~1
                sdec = m.group()[:-2].decode('utf-16le')
                self.strings[va_u] = sdec
        ts = next((s for s in self.sections if s[0] in ('.text', 'text')), None)
        if ts is None:
            # find first executable-looking section
            ts = self.sections[0]
        self.text_va = ts[1]
        self.text_end = ts[1] + ts[4]
        # disassemble with skipdata on to not stop at literal pools
        self.md.skipdata = True
        self.insns = list(self.md.disasm(bytes(self.img[self.text_va:self.text_end]), self.text_va))
        self.insn_idx = {ins.address: i for i, ins in enumerate(self.insns)}
        self._xrefs = None

    @property
    def xrefs_all(self):
        if self._xrefs is None:
            self._xrefs = build_all_xrefs(self)
        return self._xrefs

    def refs_to_str(self, s, exact=False):
        out = []
        for va, st in self.strings.items():
            if (exact and st == s) or (not exact and s in st):
                refs = set(self.xrefs_all.get(va, set()))
                for pr in ptr_refs(self, va):
                    refs.update(self.xrefs_all.get(pr, set()))
                for r in sorted(refs):
                    if r in self.insn_idx:
                        out.append((r, va, st))
        return out

    def disasm(self, start, end):
        if start not in self.insn_idx:
            # find nearest >= start
            cands = [a for a in self.insn_idx if a >= start and a < start + 16]
            if not cands: return ""
            start = min(cands)
        idx = self.insn_idx[start]
        out = []
        for ins in self.insns[idx:]:
            if ins.address >= end: break
            out.append("%06x: %-8s %s" % (ins.address, ins.mnemonic, ins.op_str))
        return "\n".join(out)

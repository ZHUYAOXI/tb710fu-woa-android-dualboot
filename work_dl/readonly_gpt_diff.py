"""只读对比设备当前 GPT 与包内参考表，定位差异分区。绝不写设备。"""
import os
import sys
import uuid

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession

OUT = r"D:\shuaji\work_dl\build"


def parse(raw, esz=128, nent=96):
    d = {}
    for i in range(nent):
        e = raw[i*esz:(i+1)*esz]
        if e[:16] == bytes(16):
            continue
        nm = e[56:128].decode('utf-16le', 'ignore').split('\x00')[0]
        f, l = __import__('struct').unpack_from('<QQ', e, 32)
        d[nm] = (e[:16].hex(), f, l, e[54])
    return d


def show_diff(tag, a, b):
    keys = sorted(set(a) | set(b))
    diffs = 0
    for k in keys:
        if a.get(k) != b.get(k):
            diffs += 1
            print(f"  {tag} {k}: dev={a.get(k)} ref={b.get(k)}")
    if diffs == 0:
        print(f"  {tag}: IDENTICAL")
    return diffs


def main():
    s = EdlSession(ack_timeout=120)
    try:
        dev0 = parse(s.read_sectors(0, 2, 1), nent=32)
        dev4 = parse(s.read_sectors(4, 2, 3), nent=96)
        for name, lun, dev, nent in (
            ("LUN0 vs l0_ent_b.bin (Windows)", 0, dev0, 32),
            ("LUN0 vs l0_ent_a_custom.bin (Android)", 0, dev0, 32),
            ("LUN4 vs l4_ent_b2.bin (Windows)", 4, dev4, 96),
            ("LUN4 vs l4_stock_ent.bin (Android)", 4, dev4, 96),
        ):
            ref = parse(open(os.path.join(OUT, name.split(" vs ")[1].split(" ")[0]), "rb").read(), nent=nent)
            print("===", name, "===")
            show_diff("PART", dev, ref)
    finally:
        s.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

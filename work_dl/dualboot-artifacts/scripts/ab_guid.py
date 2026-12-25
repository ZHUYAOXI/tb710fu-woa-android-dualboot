import struct,uuid
base=r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"
def ents(g):
    h=g[4096:4096+92]; el=struct.unpack_from("<Q",h,72)[0]; n=struct.unpack_from("<I",h,80)[0]; esz=struct.unpack_from("<I",h,84)[0]
    b=g[el*4096:el*4096+n*esz]; out={}
    for i in range(n):
        e=b[i*esz:(i+1)*esz]
        if e[:16]==bytes(16): continue
        nm=e[56:128].decode("utf-16le").split("\0")[0]; tg=uuid.UUID(bytes_le=bytes(e[:16])); out[nm]=str(tg)
    return out
for i in (0,4):
    g=open(base+rf"\gpt_main{i}.bin","rb").read(); e=ents(g); names=sorted(set(n[:-2] for n in e if n.endswith("_a") and n[:-2]+"_b" in e))
    print("LUN",i,"pairs",len(names))
    for nm in names:
        a=e[nm+"_a"];b=e[nm+"_b"]
        if a!=b: print(" DIFF",nm,a,b)
        else: print(" same",nm,a)

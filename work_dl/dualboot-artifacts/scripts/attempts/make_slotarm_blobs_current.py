import os,sys,struct
KIT=r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64"
sys.path.insert(0,os.path.join(KIT,"kit")); import app; app.setup()
from tb import sources
sys.path.insert(0,r"D:\shuaji\_tools"); import mac_adapt_flash as maf
out=r"D:\shuaji\_work\slotarm"; tmp=r"D:\shuaji\mac-iso\adapt\tmp"
src=sources.EdlSource(sources.find_loader(), os.path.join(app.WORK,"device","edl-slotarm-read-%s"%__import__("time").strftime("%H%M%S")+".log"))
src.read_sectors(4,1048542,34,os.path.join(out,"before_flash_lun4_back.bin"))
print("read back ok")
front=bytearray(open(os.path.join(out,"before_flash_lun4_front.bin"),"rb").read()); back=bytearray(open(os.path.join(out,"before_flash_lun4_back.bin"),"rb").read())
hf,hsf,elf,nf,eszf,eofff,ef=maf.hdr_info(bytes(front),0); alt=struct.unpack_from("<Q",front,hf+32)[0]; total4=alt+1
hb,hsb,elb,nb,eszb,eoffb,eb=maf.hdr_info(bytes(back),total4-34)
ents=bytearray(ef); names=maf.names_of(ents,nf,eszf); ia=names["boot_a"]; ib=names["boot_b"]
print("total4",total4,"need_swap",bytes(ents[ib*eszf:ib*eszf+16])==maf.QCOM_INACTIVE)
for nm,ia_ in names.items():
    if not nm.endswith("_a"): continue
    base=nm[:-2]; ib_=names.get(base+"_b")
    if ib_ is None: continue
    ta=bytes(ents[ia_*eszf:ia_*eszf+16]); tb=bytes(ents[ib_*eszf:ib_*eszf+16])
    if ta!=tb: ents[ia_*eszf:ia_*eszf+16]=tb; ents[ib_*eszf:ib_*eszf+16]=ta
    va,vb=(0x3A,0x7F) if base=="boot" else (0x00,0x04)
    ents[ia_*eszf+54]=va; ents[ib_*eszf+54]=vb
maf.store_ents(front,hf,hsf,eofff,bytes(ents)); maf.store_ents(back,hb,hsb,eoffb,bytes(ents))
open(os.path.join(out,"slotarm_blob_front.bin"),"wb").write(front); open(os.path.join(out,"slotarm_blob_back.bin"),"wb").write(back)
print("new blobs written",len(front),len(back),"boot_b attr",hex(ents[ib*eszf+54]))

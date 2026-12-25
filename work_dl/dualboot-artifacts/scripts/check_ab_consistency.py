import os,hashlib,json
bk=r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319"
def sha(n):
    p=os.path.join(bk,n+".bin")
    if not os.path.exists(p): return None
    h=hashlib.sha256(); f=open(p,"rb"); 
    while True:
        b=f.read(1<<24)
        if not b: break
        h.update(b)
    return h.hexdigest()
for n in ("dtbo","init_boot","vendor_boot","recovery","vbmeta_system","vbmeta","boot","abl"):
    a=sha(n+"_a"); b=sha(n+"_b")
    print(f"{n:14} a={a and a[:16]}  b={b and b[:16]}  same={a==b}")
print("all files in backup starting with these:")
for x in sorted(os.listdir(bk)):
    if x.endswith('.bin') and any(x.startswith(k) for k in ('dtbo','init_boot','vendor_boot','vbmeta_system','recovery_b')): print(' ',x,os.path.getsize(os.path.join(bk,x)))

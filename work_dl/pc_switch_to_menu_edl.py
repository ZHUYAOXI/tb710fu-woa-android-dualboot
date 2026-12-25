import os, sys, struct, time

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession

OUT = r"D:\shuaji\work_dl\build"

# Switch device in 9008 (Firehose) cleanly back to U-Boot menu slot B (LUN2) and reset.
# Safe if Windows / U-Boot / bootloop is stuck. Do NOT run while another EDL session is active.
sess = EdlSession(ack_timeout=120)
try:
    l4_ent_b = open(os.path.join(OUT, "l4_ent_b.bin"), "rb").read()
    l4_hp_b  = open(os.path.join(OUT, "l4_hp_b.bin"), "rb").read()
    l4_hb_b  = open(os.path.join(OUT, "l4_hb_b.bin"), "rb").read()
    # verify LUN4 backup entries LBA from live backup header
    hb = sess.read_sectors(4, 1048575, 1)
    assert hb[:8] == b"EFI PART"
    b_ent_lba = struct.unpack_from("<Q", hb, 72)[0]
    sess.write_bytes_and_verify(4, 2, l4_ent_b, "LUN4 primary entries B")
    sess.write_bytes_and_verify(4, b_ent_lba, l4_ent_b, "LUN4 backup entries B")
    sess.write_bytes_and_verify(4, 1, l4_hp_b, "LUN4 primary header B")
    sess.write_bytes_and_verify(4, 1048575, l4_hb_b, "LUN4 backup header B")

    # Also LUN0 GPT state B vbmeta_system byte54? Keep current LUN0 entries untouched except clear misc (safer)
    # Clear misc LBA 9096 count 256
    z = bytes(4096 * 16)
    for i in range(16):
        # write via tiny temp file + cmd_program (write_bytes_and_verify creates temp file too, use it per 16KB? too many calls; write 1MiB once)
        pass
    sess.write_bytes_and_verify(0, 9096, bytes(4096 * 256), "misc zero 1MiB")
    sess.set_boot_lun(2)
    # sanity active slot
    h = sess.read_sectors(4, 1, 1)
    ents = sess.read_sectors(4, 2, 3)
    ba = bb = None
    for i in range(96):
        e = ents[i*128:(i+1)*128]
        nm = e[56:128].decode('utf-16le', 'ignore').split('\x00')[0]
        if nm == 'boot_a': ba = e[54]
        if nm == 'boot_b': bb = e[54]
    print(f"Verified before reset: boot_a byte54={ba:#x}, boot_b byte54={bb:#x}", flush=True)
    assert (ba & 0x04) == 0 and (bb & 0x04) != 0
    sess.reset()
    print("Reset to U-Boot menu (B / LUN2) sent.", flush=True)
finally:
    sess.close()

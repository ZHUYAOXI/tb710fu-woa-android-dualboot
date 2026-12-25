"""从 UniXNU 串口进 9008，把 LUN0 State B 恢复为标准 GUID 表以排查 Windows 转圈，复位到 B 槽。"""
import os, sys, time, serial

sys.path.insert(0, r"D:\shuaji\work_dl")
from edl_session import EdlSession
from fix_b_trust import read_gpt

OUT = r"D:\shuaji\work_dl\build"


def trigger_edl():
    try:
        s = serial.Serial("COM6", 115200, timeout=0.3)
        time.sleep(0.3)
        s.reset_input_buffer()
        s.write(b"edl\r\n")
        t = time.time()
        out = b""
        while time.time() - t < 2:
            try:
                d = s.read(4096)
                if d:
                    out += d
                else:
                    break
            except Exception:
                break
        print("SERIAL edl:", out.decode("utf-8", "replace").strip(), flush=True)
        try:
            s.close()
        except Exception:
            pass
    except Exception as e:
        print("SERIAL edl skipped:", e, flush=True)


def main():
    trigger_edl()
    sess = None
    for attempt in range(6):
        try:
            sess = EdlSession(ack_timeout=120)
            break
        except Exception as e:
            print("9008 connect attempt %d failed: %s" % (attempt + 1, str(e)[:120]), flush=True)
            time.sleep(2)
    if sess is None:
        raise RuntimeError("cannot connect 9008; please re-enter 9008 manually")
    try:
        l0, _ = read_gpt(sess, 0)
        l4, _ = read_gpt(sess, 4)
        print("=== BEFORE ===", flush=True)
        print("  LUN4 boot_b=0x%02x | LUN0 vbmeta_system_b=0x%02x w_esp_type=%s windows_type=%s" % (
            l4["boot_b"]["byte54"], l0["vbmeta_system_b"]["byte54"],
            l0["w_esp"]["type_guid"], l0["windows"]["type_guid"]), flush=True)
        ent0 = open(os.path.join(OUT, "l0_ent_b.bin"), "rb").read()
        sess.write_bytes_and_verify(0, 2, ent0, "LUN0 primary entries State B STANDARD GUID")
        sess.write_bytes_and_verify(0, 61390843, ent0, "LUN0 backup entries State B STANDARD GUID")
        sess.write_bytes_and_verify(0, 1, open(os.path.join(OUT, "l0_hp_b.bin"), "rb").read(), "LUN0 primary header State B STANDARD GUID")
        sess.write_bytes_and_verify(0, 61390847, open(os.path.join(OUT, "l0_hb_b.bin"), "rb").read(), "LUN0 backup header State B STANDARD GUID")
        sess.write_bytes_and_verify(0, l0["misc"]["start"], bytes(4096 * 256), "misc 1MiB zero")
        l0c, _ = read_gpt(sess, 0)
        print("=== VERIFY: w_esp_type=%s windows_type=%s ===" % (
            l0c["w_esp"]["type_guid"], l0c["windows"]["type_guid"]), flush=True)
        sess.set_boot_lun(2)
        print("RESET into B slot (UniXNU -> Windows)...", flush=True)
        sess.reset()
        time.sleep(2)
    finally:
        sess.close()


if __name__ == "__main__":
    main()

import os, sys, struct, hashlib, time

KIT = r"D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64"
sys.path.insert(0, os.path.join(KIT, "tools"))

# Import tb.edl_launch first (doesn't touch sys.argv at import)
from tb.edl_launch import patch as patch_ack_wait

# Temporarily set sys.argv before importing edlclient.edl (module-level docopt parses sys.argv)
_orig_argv = list(sys.argv)
sys.argv = ['edl', 'nop']
import edlclient.edl as edl_mod
sys.argv = _orig_argv

DEFAULT_LOADER = os.path.join(KIT, "firmware", "lenovo-zuxos-495", "xbl_s_devprg_ns.melf")


def install_banner_fix(seconds=15.0):
    """edlclient's firehose.connect() reads the loader's startup banner with cdc.read(timeout=None),
    which returns b'' immediately when no bytes are pending yet. When the devprg loader is slow to
    print its banner (observed after UniXNU UEFI had run), the banner is missed and later gets mixed
    into the XML response stream, breaking configure() with TypeError on cmd_read_buffer.
    Fix: wait for banner bytes to arrive, drain the burst (quiet-period), then feed it to the
    original connect() through a temporary cdc.read wrapper."""
    from edlclient.Library import firehose as fhmod
    cls = fhmod.firehose
    if getattr(cls, '_wb_banner_fix', False):
        return
    orig_connect = cls.connect

    def connect_with_banner_wait(self):
        import time as _t
        cdc = self.cdc
        buf = bytearray()
        t0 = _t.time()
        try:
            dev = cdc.device
        except Exception:
            dev = None
        # 1) wait for the loader banner to start arriving
        while dev is not None and (_t.time() - t0) < seconds:
            try:
                if dev.in_waiting > 0:
                    break
            except Exception:
                break
            _t.sleep(0.05)
        # 2) drain banner burst, stop after ~0.25s silence
        quiet = 0
        while dev is not None and (_t.time() - t0) < seconds + 10:
            try:
                iw = dev.in_waiting
            except Exception:
                break
            if iw > 0:
                try:
                    chunk = cdc.read(length=iw, timeout=200)
                except Exception:
                    break
                if chunk:
                    buf += chunk
                    quiet = 0
                    continue
            else:
                if buf and quiet >= 5:
                    break
                quiet += 1
                _t.sleep(0.05)
        if buf:
            print("[EDL] loader banner captured before connect(): %d bytes" % len(buf), flush=True)
        else:
            print("[EDL] WARNING: no loader banner seen within %.1fs" % seconds, flush=True)
        fifo = bytearray(buf)
        orig_read = cdc.read

        def read_from_fifo(length=None, timeout=-1):
            if fifo:
                n = len(fifo) if (length is None or length > len(fifo)) else length
                out = bytes(fifo[:n])
                del fifo[:n]
                return out
            return orig_read(length, timeout)

        cdc.read = read_from_fifo
        try:
            return orig_connect(self)
        finally:
            try:
                del cdc.read
            except Exception:
                cdc.read = orig_read

    cls.connect = connect_with_banner_wait
    cls._wb_banner_fix = True


def file_sha256(path, nbytes=None):
    h = hashlib.sha256()
    left = os.path.getsize(path) if nbytes is None else nbytes
    with open(path, "rb") as f:
        while left > 0:
            b = f.read(min(left, 4 << 20))
            if not b:
                raise IOError(f"short read on {path}")
            h.update(b)
            left -= len(b)
    return h.hexdigest()


def parse_digest_ret(ret):
    """Normalize cmd_getsha256digest return value to lowercase hex sha256 or None."""
    if ret is False or ret is None:
        return None
    if isinstance(ret, bytes):
        ret = ret.decode('ascii', 'ignore')
    if isinstance(ret, list):
        for item in ret:
            s = str(item)
            if 'Digest' in s or len(s.strip()) == 64:
                ret = s
                break
        else:
            return None
    s = str(ret).strip()
    if 'Digest' in s:
        s = s.split('Digest')[-1]
    s = s.strip().strip(':').strip()
    # sometimes hex bytes string like b'...' or hex string
    hexpart = ''.join(ch for ch in s if ch in '0123456789abcdefABCDEF')
    if len(hexpart) == 64:
        return hexpart.lower()
    return None


class EdlSession:
    def __init__(self, loader=DEFAULT_LOADER, ack_timeout=120):
        patch_ack_wait(ack_timeout)
        install_banner_fix(15.0)
        args = dict(edl_mod.args)
        args['--loader'] = loader
        args['--memory'] = 'ufs'
        args['--skipstorageinit'] = False
        args['--skipresponse'] = False
        args['--skipwrite'] = False
        self.m = edl_mod.main(args, '')   # imported='' => self.imported = True (keep connection open)
        rc = self.m.run()
        if self.m.fh is None or self.m.cdc is None or not getattr(self.m.cdc, 'connected', False):
            raise RuntimeError(f"Failed to connect Firehose session (rc={rc})")
        self.fh = self.m.fh.firehose
        self.cfg = self.fh.cfg
        # Prevent infinite USB bulk reads (edl.py sets cdc.timeout=None in firehose mode)
        self.m.cdc.timeout = 10000  # 10 seconds in milliseconds
        self.sector_size = self.cfg.SECTOR_SIZE_IN_BYTES
        if self.sector_size != 4096:
            raise RuntimeError(f"Unexpected sector size {self.sector_size} (expected 4096)")

    def read_sectors(self, lun, lba, sectors):
        r = self.fh.cmd_read_buffer(lun, lba, sectors, display=False)
        if hasattr(r, 'data'):
            data = bytes(r.data)
            if not getattr(r, 'resp', True) and not data:
                raise IOError(f"read failed at lun {lun} lba {lba}")
        else:
            data = bytes(r)
        if len(data) != sectors * self.sector_size:
            raise IOError(f"short read lun {lun} lba {lba}: got {len(data)} expected {sectors*self.sector_size}")
        return data

    def get_digest(self, lun, lba, sectors):
        ret = self.fh.cmd_getsha256digest(lun, lba, sectors)
        return parse_digest_ret(ret), ret

    def verify_range_chunks(self, lun, lba, nbytes, path, label="", chunk_sectors=65536):
        """Verify on-device sha256 per 256 MiB chunk against local file chunk sha256 (no giant USB readback)."""
        assert nbytes % self.sector_size == 0
        total_sectors = nbytes // self.sector_size
        assert os.path.getsize(path) == nbytes, (os.path.getsize(path), nbytes)
        t0 = time.time()
        h_full = hashlib.sha256()
        with open(path, "rb") as f:
            done_sec = 0
            idx = 0
            while done_sec < total_sectors:
                cs = min(chunk_sectors, total_sectors - done_sec)
                buf = f.read(cs * self.sector_size)
                assert len(buf) == cs * self.sector_size
                h_full.update(buf)
                want_c = hashlib.sha256(buf).hexdigest()
                got_c, raw = self.get_digest(lun, lba + done_sec, cs)
                if got_c is None or got_c.lower() != want_c:
                    raise RuntimeError(f"CHUNK {idx} (lba {lba+done_sec}, sec {cs}) SHA MISMATCH on {label}: dev={got_c} raw={raw!r} want={want_c}")
                done_sec += cs
                idx += 1
                if idx % 16 == 0 or done_sec == total_sectors:
                    print(f"[VERIFY {label}] {done_sec}/{total_sectors} sectors verified ({done_sec*100/total_sectors:.1f}%) in {time.time()-t0:.1f}s...", flush=True)
        full_sha = h_full.hexdigest()
        print(f"[VERIFY OK] {label} ALL {idx} chunks verified via device digest in {time.time()-t0:.1f}s (file sha256={full_sha[:16]}...)", flush=True)
        return full_sha

    def write_and_verify(self, lun, lba, path, label="", verify_full_readback=False, workdir=None):
        fsize = os.path.getsize(path)
        if fsize % self.sector_size != 0:
            raise ValueError(f"{path} size {fsize} not multiple of {self.sector_size}")
        want_sha = file_sha256(path)
        print(f"[WRITE] {label or os.path.basename(path)} -> LUN{lun} LBA {lba}, {fsize} bytes, sha256={want_sha[:16]}...", flush=True)
        t0 = time.time()
        ok = self.fh.cmd_program(lun, lba, path, display=False)
        if not ok:
            raise RuntimeError(f"cmd_program failed for {path}")
        print(f"[WRITE DONE] {label} write took {time.time()-t0:.1f}s; verifying in 256MiB chunks...", flush=True)
        return self.verify_range_chunks(lun, lba, fsize, path, label=label)

    def write_bytes_and_verify(self, lun, lba, data: bytes, label=""):
        tmp = os.path.join(r"D:\shuaji\work_dl", "gpt_write_tmp.bin")
        with open(tmp, "wb") as f:
            f.write(data)
        try:
            # for tiny buffers also compare raw bytes directly via cmd_read_buffer
            ok = self.fh.cmd_program(lun, lba, tmp, display=False)
            if not ok:
                raise RuntimeError(f"cmd_program failed for {label}")
            back = self.read_sectors(lun, lba, len(data) // self.sector_size)
            if back != data:
                raise RuntimeError(f"BYTE MISMATCH on readback for {label} (LUN{lun} LBA{lba})")
            print(f"[VERIFY OK] {label}: {len(data)} bytes exact byte match at LUN{lun} LBA{lba}", flush=True)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def set_boot_lun(self, n):
        ok = self.fh.cmd_setbootablestoragedrive(n)
        if not ok:
            raise RuntimeError(f"setbootablestoragedrive({n}) failed")
        print(f"[BOOT LUN] setbootablestoragedrive({n}) -> OK", flush=True)

    def reset(self):
        print("[RESET] sending cold reset...", flush=True)
        return self.fh.cmd_reset("reset")

    def close(self):
        try:
            self.m.cdc.close()
        except Exception:
            pass


if __name__ == '__main__':
    # Read-only self-test
    s = EdlSession()
    try:
        hdr = s.read_sectors(0, 1, 1)
        print("LUN0 LBA1 sig:", hdr[:8])
        assert hdr[:8] == b"EFI PART"
        d, raw = s.get_digest(0, 1, 1)
        py_sha = hashlib.sha256(hdr).hexdigest()
        print("device digest parsed:", d, "raw ret:", repr(raw), "python sha:", py_sha)
        assert d == py_sha, "device sha256 != python sha256!"
        print("EDL SESSION SELF-TEST PASSED: read + on-device sha256 digest verified!")
    finally:
        s.close()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Robust: wait for TB710FUUEFI001 COM port (UEFI menu), open it, send 'android' and confirm."""
import sys
import time
import serial
import serial.tools.list_ports


def main():
    t0 = time.time()
    sent = False
    while time.time() - t0 < 60 and not sent:
        try:
            ports = [p for p in serial.tools.list_ports.comports()
                     if 'TB710FUUEFI001' in (p.hwid or '')]
        except Exception:
            ports = []
        for p in ports:
            try:
                s = serial.Serial(p.device, 115200, timeout=0.5)
            except Exception as e:
                print('open retry %s %.1fs %s %s' % (p.device, time.time() - t0, type(e).__name__, e), flush=True)
                time.sleep(0.1)
                continue
            print('opened %s at %.1fs' % (p.device, time.time() - t0), flush=True)
            time.sleep(0.2)
            try:
                s.reset_input_buffer()
            except Exception:
                pass
            for attempt in range(4):
                try:
                    s.write(b'android\n')
                except Exception as e:
                    print('write err', e)
                    break
                time.sleep(0.4)
                try:
                    out = s.read(65536)
                except Exception:
                    out = b''
                if out:
                    print('resp:', out.decode('utf-8', 'replace')[-300:], flush=True)
                if b'switching' in out or b'Android' in out:
                    sent = True
                    break
                print('retry android', attempt, flush=True)
            try:
                s.close()
            except Exception:
                pass
            if sent:
                break
        time.sleep(0.05)
    print('DONE sent=%s elapsed=%.1f' % (sent, time.time() - t0), flush=True)
    if not sent:
        sys.exit(2)


if __name__ == '__main__':
    main()

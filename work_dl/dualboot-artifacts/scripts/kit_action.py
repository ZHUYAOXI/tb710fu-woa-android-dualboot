import os, sys, time

KIT = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64'
sys.path.insert(0, os.path.join(KIT, 'kit'))
import app
app.setup()

args = sys.argv[1:]
action = args[0] if args else 'probe'

if action == 'probe':
    st = app.DEV.probe()
    print('kind:', st.kind, 'adb_serial:', getattr(st, 'adb_serial', None), 'model:', getattr(st, 'model', None),
          'soc_serial:', getattr(st, 'soc_serial', None), 'usb_sn:', getattr(st, 'usb_sn', None),
          'detail:', getattr(st, 'detail', None))
    print('usb_error:', app.DEV.usb_error)
elif action == 'enter9008':
    st = app.DEV.probe()
    print('before:', st.kind, getattr(st, 'model', None), getattr(st, 'soc_serial', None))
    if st.kind == 'android':
        ok, val, bad = app.DEV.reboot_edl(st)
        print('reboot_edl ok=', ok, 'val=', val, 'bad_sn=', bad)
    elif st.kind == '9008':
        print('already 9008, usb_sn=', st.usb_sn)
    else:
        print('not in android/9008:', st.kind, getattr(st, 'detail', None))
    time.sleep(1.0)
    st2 = app.DEV.probe()
    print('after:', st2.kind, 'usb_sn:', getattr(st2, 'usb_sn', None), 'detail:', getattr(st2, 'detail', None))
    print('usb_error:', app.DEV.usb_error)
    print('driver check:', app.P.edl_driver_problem()[0])
elif action == 'check':
    rc = app.tool(['check', *args[1:]])
    print('CHECK_RC=', rc)
    sys.exit(rc if isinstance(rc, int) else 1)
elif action == 'backup':
    rc = app.tool(['backup', *args[1:]])
    print('BACKUP_RC=', rc)
    sys.exit(rc if isinstance(rc, int) else 1)
elif action == 'goto9008':
    end = time.monotonic() + 240
    st = app.DEV.probe()
    while time.monotonic() < end:
        st = app.DEV.probe()
        if st.kind == 'android' and st.model == 'TB710FU' and st.soc_serial:
            break
        time.sleep(2)
    print('ready state:', st.kind, getattr(st, 'adb_serial', None), getattr(st, 'model', None), getattr(st, 'soc_serial', None))
    if st.kind == 'android' and st.model == 'TB710FU' and st.soc_serial:
        ok, val, bad = app.DEV.reboot_edl(st)
        print('reboot_edl ok=', ok, 'bad_sn=', bad)
        print('val kind:', getattr(val, 'kind', val))
        time.sleep(1)
        st2 = app.DEV.probe()
        print('after:', st2.kind, 'usb_sn:', getattr(st2, 'usb_sn', None), 'detail:', getattr(st2, 'detail', None))
        print('driver check:', app.P.edl_driver_problem()[0])
    else:
        print('not ready')
        sys.exit(2)
elif action == 'wait_android':
    for i in range(120):
        st = app.DEV.probe()
        if st.kind == 'android':
            print('android online:', st.adb_serial, st.model, st.soc_serial)
            break
        time.sleep(2)
    else:
        print('timeout; last state:', st.kind, getattr(st, 'detail', None))
        sys.exit(2)
else:
    rc = app.tool(args)
    print('TOOL_RC=', rc)
    sys.exit(rc if isinstance(rc, int) else 1)

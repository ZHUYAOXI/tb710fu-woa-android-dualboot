#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TB710FU (小新 Pad Pro GT) 免解锁 (BL 锁定) 刷 Windows 11 ARM64 —— 可复用脚本 v1.0

基于 2026-12-17 一次成功实机操作整理（ZUXOS 1.5.04.519, TB710FU 8+256）:
  - deinthoedoka/TB710FU-WOA 的 2026-12-12 直刷包（boot_a / misc_zero / super_esp / win11_userdata）
  - lich-wang/tb710fu-hyperos 的 9008 工具链（bkerler/edl）与 CN 17.0.04.279 ABL
  - 启动链：CN279 ABL（只信任 AOSP testkey）→ vbmeta_a（原厂描述符布局、testkey 重签、
    boot 链公钥换成 testkey）→ boot_a（WoA U-Boot，testkey 重签、rollback_index_location=3）

用法（用 HyperOS flashkit 的 runtime python 运行）:
  <KIT>\\runtime\\windows-x64\\python\\python.exe woa_unlockfree.py --kit <KIT> --woa <WOA> <命令>

命令:
  status   只看当前平板状态（android / 9008 / fastboot）
  enter    进入 9008：Android 上自动 adb reboot edl；fastboot 下提示“按住音量+”后发 fastboot reboot
  check    9008 只读检查（kit 的 check）→ 设备档案 work/device/latest.json
  backup   9008 只读全量备份（kit 的 backup，约 22 GiB / 14 分钟）→ work/backup/<芯片序列号>-<时间>/
  build    不连平板：校验 WoA 包、校验备份、生成 stage/ 六个写入镜像 + manifest.json
  flash    9008：校验设备、必要时修 GPT 的 slot 标记、写入 6 个分区并逐项读回、复位

注意：check / backup / flash 都需要“全新的 9008 会话”（需要 Sahara 打出芯片序列号），
      前面的命令结束时会自动复位；每次再运行 enter 即可。
"""
import argparse
import glob
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import zlib

try:  # make Chinese output readable when the console/pipe is not UTF-8
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, 'assets')
if not os.path.isfile(os.path.join(ASSETS, 'avbtool.py')):
    ASSETS = HERE          # flat repo layout: avbtool.py / testkey live next to this script
AVBTOOL = os.path.join(ASSETS, 'avbtool.py')
TESTKEY_PEM = os.path.join(ASSETS, 'testkey_rsa4096.pem')
TESTKEY_BIN = os.path.join(ASSETS, 'testkey_rsa4096.bin')
TESTKEY_SHA1 = '2597c218aae470a130f61162feaae70afd97f011'

# 2026-12-12 直刷包里的镜像（实测成功的那一份，逐一固定哈希）
WOA_IMAGES = {
    'images/boot_a.img': '8bb345400390082460205b3dec869b9652c112ec3500d9d16bc1666c28e137f7',
    'images/misc_zero.img': '30e14955ebf1352266dc2ff8067e68104607e750abb9d3b36582b8af909fcb58',
    'images/super_esp.img': '4dcd1c7165c9e1109544d13d55a5bbbc0d7eeb13d46640a020f27c69a159e696',
    'images/win11_userdata.img': 'a63e037b18864854b94c41cfd1597f32960be67095fad03a4c886af0565d1ece',
}
ABL_PAD_SHA = '6cfa16e65c2dadd0fc557dd356e6c383c693b4c3b7f0a651d92bb9f6e38b74a8'
VBMETA_PART_SIZE = 65536
BOOT_PART_SIZE = 100663296
BOOT_ROLLBACK_LOCATION = 3
STAGE_DIRNAME = 'woa-stage'


# --------------------------------------------------------------------------- helpers
def die(msg):
    print('\n[错误] ' + str(msg), flush=True)
    raise SystemExit(1)


def sha_file(path, limit=None):
    h = hashlib.sha256()
    left = os.path.getsize(path) if limit is None else limit
    with open(path, 'rb') as f:
        while left > 0:
            b = f.read(min(32 << 20, left))
            if not b:
                break
            h.update(b)
            left -= len(b)
    return h.hexdigest()


def guess_kit(given):
    if given:
        return os.path.abspath(given)
    if os.environ.get('TB_KIT'):
        return os.path.abspath(os.environ['TB_KIT'])
    pats = [
        os.path.join(os.path.dirname(HERE), '_tools', 'flashkit', 'TB710FU-flashkit-*-windows-x64'),
        os.path.join(os.path.dirname(HERE), 'TB710FU-flashkit-*-windows-x64'),
        os.path.join(HERE, '..', 'TB710FU-flashkit-*-windows-x64'),
    ]
    hits = []
    for pat in pats:
        hits += glob.glob(pat)
    hits = [h for h in hits if os.path.isfile(os.path.join(h, 'kit', 'app.py'))]
    if hits:
        return os.path.abspath(sorted(hits)[-1])
    die('找不到 HyperOS flashkit（TB710FU-flashkit-v0.0.7-windows-x64）。请用 --kit 指定解压后的根目录，'
        '或设置环境变量 TB_KIT。')


def guess_woa(given):
    if given:
        return os.path.abspath(given)
    if os.environ.get('TB_WOA'):
        return os.path.abspath(os.environ['TB_WOA'])
    cand = os.path.join(os.path.dirname(HERE), 'tb710fu-woa-direct-20261212')
    if os.path.isdir(cand):
        return cand
    die('请用 --woa 指定 TB710FU-WOA 2026-12-12 直刷包解压目录（含 images\\ 和 tools\\ 的目录）。')


def load_kit(kit):
    """把 kit 的 kit/ 和 tools/ 加进 sys.path 并调用 app.setup()（与 kit 的 TUI 相同的环境）。"""
    kit = os.path.abspath(kit)
    app_py = os.path.join(kit, 'kit', 'app.py')
    if not os.path.isfile(app_py):
        die('%s 不像 HyperOS flashkit 根目录（缺 kit\\app.py）。' % kit)
    if not os.path.isfile(os.path.join(kit, 'runtime', 'windows-x64', 'python', 'python.exe')):
        print('[提示] 未找到 kit 自带 python；请确认路径。')
    sys.path.insert(0, os.path.join(kit, 'tools'))
    sys.path.insert(0, os.path.join(kit, 'kit'))
    import app  # noqa: E402
    app.setup()
    return app


def read_profile(app):
    p = os.path.join(app.WORK, 'device', 'latest.json')
    if not os.path.isfile(p):
        die('没有设备档案 %s：先在 9008 下跑 check。' % p)
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def find_fastboot(woa):
    cands = []
    if woa:
        cands.append(os.path.join(woa, 'tools', 'fastboot.exe'))
    c = shutil.which('fastboot')
    if c:
        cands.append(c)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def run_quiet(cmd, timeout=120):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or '') + (r.stderr or '')
    except Exception as e:  # noqa: BLE001
        return 'ERROR: %r' % (e,)


# --------------------------------------------------------------------------- argparse
def make_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--kit', default=argparse.SUPPRESS,
                        help='HyperOS flashkit 根目录（含 kit/ runtime/ firmware/ tools/）')
    common.add_argument('--woa', default=argparse.SUPPRESS, help='TB710FU-WOA 2026-12-12 直刷包目录')
    p = argparse.ArgumentParser(
        parents=[common],
        description='TB710FU WoA 免解锁（BL locked）EDL 刷机脚本 v1.0',
        epilog='示例: python woa_unlockfree.py check --kit ... --woa ...')
    sp = p.add_subparsers(dest='cmd')
    sp.add_parser('status', parents=[common], help='查看设备状态')
    sp.add_parser('enter', parents=[common], help='进入 9008')
    sp.add_parser('check', parents=[common], help='只读检查（9008）')
    sp.add_parser('backup', parents=[common], help='全量备份（9008）')
    b = sp.add_parser('build', parents=[common], help='生成待写镜像（不连设备）')
    b.add_argument('--backup', default=None, help='指定完整备份目录（默认用最新完整备份）')
    f = sp.add_parser('flash', parents=[common], help='正式写入 6 个分区（9008）')
    f.add_argument('--yes', action='store_true', help='跳过输入 FLASH 的确认')
    return p


# --------------------------------------------------------------------------- status / enter
def cmd_status(app, args):
    st = app.DEV.probe()
    print('kit 判定的状态:', st.kind, '| model:', getattr(st, 'model', None),
          '| soc:', getattr(st, 'soc_serial', None), '| usb_sn:', getattr(st, 'usb_sn', None))
    fb = find_fastboot(args.woa or guess_woa_soft())
    if fb:
        out = run_quiet([fb, 'devices'], 20).strip()
        print('fastboot devices:', out or '(无)')
    adb_ok = os.path.isfile(app.P.adb())
    print('kit adb:', app.P.adb(), '存在' if adb_ok else '缺失')
    if not adb_ok:
        print('  提示: kit 的 runtime\\windows-x64\\platform-tools 缺失时，可运行 kit 的 flash-windows.cmd → e 环境检查下载，'
              '或把 Android SDK platform-tools 文件夹放到该位置。')
    print('work 目录:', app.WORK)


def guess_woa_soft():
    try:
        return guess_woa(None)
    except SystemExit:
        return None


def cmd_enter(app, args):
    st = app.DEV.probe()
    print('当前状态: %s %s %s' % (st.kind, getattr(st, 'model', ''), getattr(st, 'soc_serial', '')))
    if st.kind == '9008':
        print('已经在 9008。')
        return 0
    if st.kind == 'android':
        ok, val, bad = app.DEV.reboot_edl(st)
        print('adb reboot edl ->', ok, getattr(val, 'kind', val))
        if not ok:
            print('adb reboot edl 失败:', val)
            return 1
        print('已进入 9008（usb_sn: %s）' % getattr(val, 'usb_sn', None))
        return 0
    woa = None
    try:
        woa = guess_woa(args.woa)
    except SystemExit:
        pass
    fb = find_fastboot(woa)
    if fb and 'fastboot' in run_quiet([fb, 'devices'], 20):
        print('检测到 fastboot 设备。将使用“按住音量＋ + fastboot reboot”进入 9008：')
        print('  1) 一只手【一直按住 音量＋ 键】不要松；')
        print('  2) 按住后，在下面按回车，脚本会执行 fastboot reboot；')
        print('  3) 重启时继续按住 音量＋ 至少 20 秒（直到电脑出现 9008），再松手。')
        try:
            input('按住音量＋后按回车（或 Ctrl+C 取消）...')
        except KeyboardInterrupt:
            return 130
        print(run_quiet([fb, 'reboot'], 60).strip())
        for i in range(90):
            time.sleep(1)
            if app.DEV.probe().kind == '9008':
                print('9008 已出现。')
                return 0
        print('90 秒内没出现 9008。请松开音量＋，等它回到 fastboot 后重新运行 enter 再试。')
        return 1
    print('当前既不是 Android/9008，也没有 fastboot 设备。请确认接线和驱动（Zadig 装 WinUSB 给 05c6:9008）。')
    return 1


# --------------------------------------------------------------------------- check / backup (delegate to kit)
def cmd_check(app, args):
    rc = app.tool(['check'])
    if rc != 0:
        die('kit check 返回 %r；看上面的输出。' % (rc,))
    prof = read_profile(app)
    print('\n==== device profile ====')
    print(' chip_serial:', prof['device'].get('chip_serial'))
    print(' slot:', prof.get('slot'), ' rollback:', prof.get('rollback'))
    print(' testkey:', prof.get('testkey'), ' ok:', prof.get('ok'))
    if not prof.get('ok'):
        die('check 结论 ok=false：这份设备不能按本流程刷（看上面的警告）。')
    if prof.get('slot') != '_a':
        die('当前活动槽是 %r；本流程只针对 a 槽。' % (prof.get('slot'),))
    print('检查通过。接下来: enter → backup。')
    return 0


def cmd_backup(app, args):
    rc = app.tool(['backup'])
    if rc != 0:
        die('kit backup 返回 %r（中断过的话可以再进 9008 后重跑 backup 续传）。' % (rc,))
    from tb import backup as bk
    d = bk.latest()
    print('最新完整备份:', d)
    print('请再复制一份该目录到别的磁盘长期保存（里面有本机唯一数据分区）。')
    return 0


# --------------------------------------------------------------------------- build
def _avbtool_module():
    spec = importlib.util.spec_from_file_location('avbtool', AVBTOOL)
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)
    return A


def _ensure_openssl():
    if shutil.which('openssl'):
        return
    for p in (r'C:\Program Files\Git\usr\bin\openssl.exe', r'C:\Program Files\Git\mingw64\bin\openssl.exe'):
        if os.path.isfile(p):
            os.environ['PATH'] = os.path.dirname(p) + os.pathsep + os.environ.get('PATH', '')
            return
    die('找不到 openssl（avbtool 签名需要它）。安装 Git for Windows 后重试，或把 openssl.exe 放入 PATH。')


def _avb_parse(tool, A, path):
    ih = A.ImageHandler(path, read_only=True)
    r = tool._parse_image(ih)
    ih._image.close()
    return r


def cmd_build(app, args):
    woa = guess_woa(args.woa)

    print('[1/6] 校验 WoA 包镜像哈希（2026-12-12 那一份） ...', flush=True)
    for rel, h in WOA_IMAGES.items():
        p = os.path.join(woa, rel)
        if not os.path.isfile(p):
            die('缺文件 %s' % p)
        got = sha_file(p)
        if got != h:
            die('%s 哈希不对：得到 %s，期望 %s。必须是 2026-12-12 原包。' % (rel, got, h))
        print('  OK', rel)

    prof = read_profile(app)
    if prof.get('slot') != '_a' or not prof.get('ok'):
        die('设备档案不是 a 槽 / check 未通过。')
    slot = prof['slot']
    chip = prof['device'].get('chip_serial')
    rb = {int(k): int(v) for k, v in prof.get('rollback', {}).items()}
    if BOOT_ROLLBACK_LOCATION not in rb:
        die('设备档案缺少 rollback[3]（boot 回滚索引）。')

    from tb import backup as bk
    bdir = os.path.abspath(args.backup) if args.backup else bk.latest()
    if not bdir:
        die('没有备份：先 enter → backup。')
    print('[2/6] 核对完整备份 %s ...' % bdir, flush=True)
    bstate = bk.load(bdir)  # complete + 逐文件 sha256
    if bstate.get('slot') != slot:
        die('备份的槽位 %r 和设备档案 %r 不一致。' % (bstate.get('slot'), slot))
    bdev = bstate.get('device', {})
    if bdev.get('chip_serial') and bdev.get('chip_serial') != chip:
        die('备份的芯片序列号和设备档案不一致（不是同一台平板）。')
    print('  备份完整、校验通过。')

    stage = os.path.join(app.WORK, STAGE_DIRNAME)
    os.makedirs(stage, exist_ok=True)
    A = _avbtool_module()
    tool = A.Avb()
    _ensure_openssl()

    # ---- 3. abl: CN279 + zero pad to 1 MiB
    print('[3/6] abl_a: CN 17.0.04.279 ABL 补零到 1 MiB ...', flush=True)
    abl_src = os.path.join(app.KIT, 'firmware', 'lenovo-cn-279', 'abl.elf')
    if not os.path.isfile(abl_src):
        die('找不到 %s（flashkit 自带 firmware\\lenovo-cn-279\\abl.elf）。' % abl_src)
    d = open(abl_src, 'rb').read()
    if len(d) > 1048576:
        die('abl.elf 比 1 MiB 还大？')
    abl = d + b'\0' * (1048576 - len(d))
    if hashlib.sha256(abl).hexdigest() != ABL_PAD_SHA:
        die('CN279 abl 补零后哈希不符（不是预期的那份 abl，stop）。')
    abl_out = os.path.join(stage, 'abl_a_cn279.img')
    open(abl_out, 'wb').write(abl)
    print('  OK', abl_out)

    # ---- 4. vbmeta_a_full from stock layout
    print('[4/6] vbmeta_a: 照抄原厂描述符，boot 链公钥换 testkey，testkey 重签 ...', flush=True)
    stock_vb_path = os.path.join(bdir, 'vbmeta%s.bin' % slot)
    if not os.path.isfile(stock_vb_path):
        die('备份里没有 %s' % stock_vb_path)
    f0, sh, sdescs, _ = _avb_parse(tool, A, stock_vb_path)
    pub = open(TESTKEY_BIN, 'rb').read()
    if len(pub) != 1032 or hashlib.sha1(pub).hexdigest() != TESTKEY_SHA1:
        die('testkey 公钥文件不对。')
    new_descs, replaced = [], 0
    for desc in sdescs:
        if type(desc).__name__ == 'AvbChainPartitionDescriptor' and desc.partition_name == 'boot':
            nd = A.AvbChainPartitionDescriptor()
            nd.partition_name = 'boot'
            nd.rollback_index_location = BOOT_ROLLBACK_LOCATION
            nd.flags = 0
            nd.public_key = pub
            new_descs.append(nd)
            replaced += 1
        else:
            new_descs.append(desc)
    if replaced != 1:
        die('原厂 vbmeta 里没有唯一的 boot 链描述符（收到 %d 个）。' % replaced)
    vbmeta_blob = tool._generate_vbmeta_blob(
        algorithm_name='SHA256_RSA4096', key_path=TESTKEY_PEM, public_key_metadata_path=None,
        descriptors=new_descs, chain_partitions_use_ab=None, chain_partitions_do_not_use_ab=None,
        rollback_index=sh.rollback_index, flags=0, rollback_index_location=sh.rollback_index_location,
        props=None, props_from_file=None, kernel_cmdlines=None, setup_rootfs_from_kernel=None,
        ht_desc_to_setup=None, include_descriptors_from_image=None,
        signing_helper=None, signing_helper_with_files=None, release_string=None,
        append_to_release_string=None, required_libavb_version_minor=sh.required_libavb_version_minor)
    if len(vbmeta_blob) > VBMETA_PART_SIZE:
        die('vbmeta 太大 (%d > %d)' % (len(vbmeta_blob), VBMETA_PART_SIZE))
    vb_out = os.path.join(stage, 'vbmeta_a_full.img')
    open(vb_out, 'wb').write(vbmeta_blob + b'\0' * (VBMETA_PART_SIZE - len(vbmeta_blob)))
    _, vh, vdescs, _ = _avb_parse(tool, A, vb_out)
    vsha1 = '?'
    for dd in vdescs:
        if type(dd).__name__ == 'AvbChainPartitionDescriptor' and dd.partition_name == 'boot':
            vsha1 = hashlib.sha1(dd.public_key).hexdigest()
    if vsha1 != TESTKEY_SHA1:
        die('生成后的 vbmeta boot 链公钥不是 testkey。')
    print('  OK', vb_out, '(%d bytes)' % VBMETA_PART_SIZE)

    # ---- 5. boot_a re-sign at device rollback index, location 3
    print('[5/6] boot_a: WoA boot 用 testkey 重签（rollback_index=%d, location=%d） ...' % (rb[3], BOOT_ROLLBACK_LOCATION), flush=True)
    woa_boot = os.path.join(woa, 'images', 'boot_a.img')
    boot_out = os.path.join(stage, 'boot_a_resign.img')
    shutil.copyfile(woa_boot, boot_out)
    _, bh, bdescs, _ = _avb_parse(tool, A, woa_boot)
    hdesc = [x for x in bdescs if type(x).__name__ == 'AvbHashDescriptor']
    props = [x for x in bdescs if type(x).__name__ == 'AvbPropertyDescriptor']
    if len(hdesc) != 1:
        die('WoA boot 里 hash 描述符数量异常：%d' % len(hdesc))
    hdesc = hdesc[0]
    if os.path.getsize(woa_boot) != BOOT_PART_SIZE:
        die('WoA boot 文件大小 %d != %d' % (os.path.getsize(woa_boot), BOOT_PART_SIZE))
    env = dict(os.environ)
    r = subprocess.run([sys.executable, AVBTOOL, 'erase_footer', '--image', boot_out],
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        die('erase_footer 失败: %s' % (r.stdout + r.stderr)[-300:])
    if os.path.getsize(boot_out) != hdesc.image_size:
        die('erase_footer 后大小 %d != hash image_size %d' % (os.path.getsize(boot_out), hdesc.image_size))
    args2 = [sys.executable, AVBTOOL, 'add_hash_footer', '--image', boot_out,
             '--partition_size', str(BOOT_PART_SIZE), '--partition_name', 'boot',
             '--hash_algorithm', 'sha256', '--salt', hdesc.salt.hex(),
             '--key', TESTKEY_PEM, '--algorithm', 'SHA256_RSA4096',
             '--rollback_index', str(rb[3]),
             '--rollback_index_location', str(BOOT_ROLLBACK_LOCATION)]
    for p in props:
        val = p.value.decode('utf-8') if isinstance(p.value, (bytes, bytearray)) else str(p.value)
        args2 += ['--prop', '%s:%s' % (p.key, val)]
    r = subprocess.run(args2, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        die('add_hash_footer 失败: %s' % (r.stdout + r.stderr)[-400:])
    _, bh2, bdescs2, _ = _avb_parse(tool, A, boot_out)
    if bh2.rollback_index != rb[3] or bh2.rollback_index_location != BOOT_ROLLBACK_LOCATION:
        die('重签后的 boot footer 不符：rollback=%d loc=%d' % (bh2.rollback_index, bh2.rollback_index_location))
    print('  OK', boot_out)

    # ---- 6. sparse expand super / userdata
    print('[6/6] 展开 Android sparse 镜像（super_esp → 272 MiB；win11_userdata → 28 GiB，需要 1–3 分钟） ...', flush=True)
    sys.path.insert(0, HERE)
    import sparse_tool  # noqa: E402

    def expanded_size(p):
        with open(p, 'rb') as f:
            h = sparse_tool.read_header(f)
        return h['total_blks'] * h['blk_sz']

    jobs = [(os.path.join(woa, 'images', 'super_esp.img'), os.path.join(stage, 'super_esp.raw')),
            (os.path.join(woa, 'images', 'win11_userdata.img'), os.path.join(stage, 'userdata.raw'))]
    need = 0
    for src_p, dst_p in jobs:
        exp = expanded_size(src_p)
        if not (os.path.isfile(dst_p) and os.path.getsize(dst_p) == exp):
            need += exp
    free = shutil.disk_usage(stage).free
    if free < need + (1 << 30):
        die('磁盘空间不够：%s 还剩 %.1f GiB，展开还需要 %.1f GiB。' % (stage, free / 2**30, need / 2**30))
    for src_p, dst_p in jobs:
        exp = expanded_size(src_p)
        if os.path.isfile(dst_p) and os.path.getsize(dst_p) == exp:
            print('  已存在，跳过', dst_p)
            continue
        print('  展开', os.path.basename(src_p), '→', os.path.basename(dst_p), flush=True)
        sparse_tool.expand(src_p, dst_p)
        if os.path.getsize(dst_p) != exp:
            die('展开后大小不对: %s' % dst_p)

    print('计算待写镜像 SHA256（含 28 GiB 的 userdata，约 1 分钟）...', flush=True)
    files = [
        ('abl_a', abl_out),
        ('vbmeta_a', vb_out),
        ('boot_a', boot_out),
        ('misc', os.path.join(woa, 'images', 'misc_zero.img')),
        ('super', os.path.join(stage, 'super_esp.raw')),
        ('userdata', os.path.join(stage, 'userdata.raw')),
    ]
    plan = []
    for name, p in files:
        plan.append({'partition': name, 'path': p, 'bytes': os.path.getsize(p), 'sha256': sha_file(p)})
        print('  %-9s %12d  %s' % (name, os.path.getsize(p), plan[-1]['sha256']))

    manifest = {
        'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'slot': slot,
        'chip_serial': chip,
        'device': prof['device'],
        'rollback': {str(k): v for k, v in rb.items()},
        'backup': bdir,
        'woa': woa,
        'stock': {
            'abl_a': sha_file(os.path.join(bdir, 'abl%s.bin' % slot)),
            'vbmeta_a': sha_file(stock_vb_path),
        },
        'files': plan,
    }
    mp = os.path.join(stage, 'manifest.json')
    with open(mp, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print('\nbuild 完成：%s' % mp)
    print('下一步: enter（重新进 9008）→ flash。')


# --------------------------------------------------------------------------- flash
def _gpt_patch(buf, base_lba, sector=4096):
    """In-place patch an LUN4 GPT buffer (starts at LBA base_lba):
    clear the `unbootable` bit (byte 54) for every active *_a entry and recompute CRCs.
    Returns number of entries changed, or None if no EFI PART header in buffer."""
    h = buf.find(b'EFI PART')
    if h < 0:
        return None
    hsize = struct.unpack_from('<I', buf, h + 12)[0]
    entries_lba = struct.unpack_from('<Q', buf, h + 72)[0]
    n = struct.unpack_from('<I', buf, h + 80)[0]
    esz = struct.unpack_from('<I', buf, h + 84)[0]
    eoff = (entries_lba - base_lba) * sector
    if eoff < 0 or eoff + n * esz > len(buf):
        die('GPT buffer 不够大（entries off=%d, n=%d, esz=%d, len=%d）' % (eoff, n, esz, len(buf)))
    changed = 0
    for j in range(n):
        e = eoff + j * esz
        name = bytes(buf[e + 56:e + 128]).decode('utf-16le', 'ignore').split('\0')[0]
        b = buf[e + 54]
        if name.endswith('_a') and (b & 0x0f) != 0:
            nb = (b | 0x40 | 0x30) & ~0x80 & 0xff  # successful=1, tries=3, unbootable=0 (woa_prep 同样的规则)
            if nb != b:
                buf[e + 54] = nb
                changed += 1
    if changed:
        ecrc = zlib.crc32(bytes(buf[eoff:eoff + n * esz])) & 0xffffffff
        struct.pack_into('<I', buf, h + 88, ecrc)
        struct.pack_into('<I', buf, h + 16, 0)
        hcrc = zlib.crc32(bytes(buf[h:h + hsize])) & 0xffffffff
        struct.pack_into('<I', buf, h + 16, hcrc)
    return changed


def _fix_gpt_unbootable(src, app):
    """If ABL marked boot_a unbootable after a failed attempt, clear it (same as woa_prep) via LUN4 GPT."""
    import tb.layout as layout
    from tb import flash
    st = layout.ab_state(src.parts['boot_a']['flags'])
    if not st.get('unbootable'):
        print('slot a unbootable 标志:', st.get('unbootable'), '（无需修）')
        return False
    if src.parts['boot_a']['lun'] != 4:
        die('boot_a 不在 LUN4？分区表异常。')
    total = src.luns.get(4)
    if not total:
        die('读不到 LUN4 总扇区数（src.luns）。')
    tmpdir = os.path.join(app.WORK, STAGE_DIRNAME, 'gptfix')
    os.makedirs(tmpdir, exist_ok=True)
    print('检测到 boot_a unbootable=yes —— 用 woa_prep 同样的规则修 GPT（主/备）...', flush=True)

    def rw(start_lba, label, base_off):
        f = os.path.join(tmpdir, '%s.bin' % label)
        src.read_sectors(4, start_lba, 8, f)
        buf = bytearray(open(f, 'rb').read())
        ch = _gpt_patch(buf, start_lba)
        if ch is None:
            die('%s: 没找到 EFI PART' % label)
        print('  %s: 修改 %d 个条目' % (label, ch))
        if ch:
            open(f, 'wb').write(buf)
            src.edl('ws', start_lba, f, '--lun=4')
            rb = os.path.join(tmpdir, label + '.rb.bin')
            src.read_sectors(4, start_lba, 8, rb)
            if open(rb, 'rb').read() != bytes(buf):
                die('%s 读回不一致！停止，平板留在 9008。' % label)
            print('  %s 读回一致' % label)

    rw(0, 'primary', 0)
    rw(total - 8, 'backup', total - 8)
    parts2 = src.reread_parts()
    st2 = layout.ab_state(parts2['boot_a']['flags'])
    print('修复后 slot a:', st2)
    if st2.get('unbootable'):
        die('修复后 boot_a 仍 unbootable，停止。')
    return True


def cmd_flash(app, args):
    from tb import flash, layout, sources
    woa = guess_woa(args.woa)
    stage = os.path.join(app.WORK, STAGE_DIRNAME)
    mp = os.path.join(stage, 'manifest.json')
    if not os.path.isfile(mp):
        die('没有 %s：先 build。' % mp)
    manifest = json.load(open(mp, encoding='utf-8'))
    prof = read_profile(app)
    chip = prof['device'].get('chip_serial')
    if manifest.get('chip_serial') != chip:
        die('manifest 的芯片序列号和当前设备档案不一致：重新 build。')

    loader = sources.find_loader()
    import datetime
    logfile = os.path.join(app.WORK, 'device', 'edl-woa-flash-%s.log' %
                           datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
    print('连接 9008（必须刚刚进入的全新会话）...', flush=True)
    src = sources.EdlSource(loader, logfile)
    sah = src.sahara or {}
    print('sahara:', sah)
    if sah.get('chip_serial') != chip:
        die('这次连接没读到芯片序列号（sahara=%r）。\n'
            '说明不是全新的 9008 会话：先复位、再 `enter` 重新进入 9008，然后马上跑 flash。' % (sah,))
    if sah.get('hwid') != prof['device'].get('hwid') or sah.get('pk_hash') != prof['device'].get('pk_hash'):
        die('连上的 9008 设备 HWID / OEM 公钥哈希和设备档案不一致——不是同一台/同一型号。')
    if src.slot != manifest.get('slot', '_a'):
        die('当前槽 %r != %r。' % (src.slot, manifest.get('slot')))
    print('设备确认: chip=%s slot=%s' % (chip, src.slot))

    # warn when current abl/vbmeta differ from the stock backup (means a previous attempt ran)
    cur = src.read(['abl_a', 'vbmeta_a'])
    cur_hashes = {n: hashlib.sha256(b).hexdigest() for n, b in cur.items()}
    stock = manifest.get('stock', {})
    if cur_hashes.get('abl_a') != stock.get('abl_a') or cur_hashes.get('vbmeta_a') != stock.get('vbmeta_a'):
        print('[注意] 当前 abl_a / vbmeta_a 和制作时的原厂备份不同（之前跑过 / 上次中断？）——将继续覆盖。')

    # fix unbootable flag if a past failed attempt set it
    _fix_gpt_unbootable(src, app)

    # validate target sizes & overlap
    rows = []
    for item in manifest['files']:
        p = flash.target(src, item['partition'], item['bytes'])
        rows.append((item, p))
        print('  %-9s LUN %d start %d  %12d bytes  sha256 %s' % (
            item['partition'], p['lun'], p['start'], item['bytes'], item['sha256'][:16] + '…'))
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a = rows[i][1]; b = rows[j][1]
            if flash.overlaps({'lun': a['lun'], 'start': a['start'], 'sectors': (rows[i][0]['bytes'] + 4095) // 4096},
                              {'lun': b['lun'], 'start': b['start'], 'sectors': (rows[j][0]['bytes'] + 4095) // 4096}):
                die('目标分区区域重叠：%s / %s' % (rows[i][0]['partition'], rows[j][0]['partition']))

    if not args.yes:
        print('\n将写入上面 6 个分区（清空 Android/userdata，不可恢复）。')
        ans = input('输入大写 FLASH 确认，其他任意输入取消: ').strip()
        if ans != 'FLASH':
            print('已取消，没有写入。')
            return 1

    print('\n开始写入（不要拔线！）...', flush=True)
    wdir = os.path.join(app.WORK, 'woa-write')
    os.makedirs(wdir, exist_ok=True)
    w = flash.Writer(src, wdir)
    for item in manifest['files']:
        w.write_file(item['partition'], item['path'],
                     {'bytes': item['bytes'], 'sha256': item['sha256']})
    print('\n6 个分区全部写入并读回一致。复位中...', flush=True)
    src.reset()
    print('已发送复位。等 10–25 分钟让 Windows 首次启动（会自动装驱动并重启一次）……')
    print('若 30 秒内又回到 fastboot 并红警告：看 README「失败排查」。')
    return 0


# --------------------------------------------------------------------------- main
def main(argv=None):
    parser = make_parser()
    args = parser.parse_args(argv)
    if not getattr(args, 'cmd', None):
        parser.print_help()
        return 2
    args.kit = getattr(args, 'kit', None)
    args.woa = getattr(args, 'woa', None)
    kit = guess_kit(args.kit)
    args.kit = kit
    if args.cmd in ('build', 'flash'):
        args.woa = guess_woa(args.woa)
    print('KIT =', kit)
    if getattr(args, 'woa', None):
        print('WOA =', args.woa)
    app = load_kit(kit)
    fn = {
        'status': cmd_status, 'enter': cmd_enter, 'check': cmd_check,
        'backup': cmd_backup, 'build': cmd_build, 'flash': cmd_flash,
    }[args.cmd]
    rc = fn(app, args)
    return 0 if rc is None else rc


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except KeyboardInterrupt:
        print('\n已中断。')
        sys.exit(130)
    except Exception as e:  # noqa: BLE001
        print('\n[异常] %r' % (e,))
        import traceback
        traceback.print_exc()
        sys.exit(1)

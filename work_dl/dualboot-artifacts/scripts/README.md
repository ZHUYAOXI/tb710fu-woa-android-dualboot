# scripts

`autoslot.sh` / `autoslot_watch.sh` / `ksu_stage.sh` / `autoslot.rc` 是**实际跑在设备上的那四份**（原样）。

其它 `*.py` 是操作机上的工具（从 `D:\shuaji\_tools\` 拷来），**里面写死了我们机器的路径**：

```python
KIT     = r'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64'
MACROOT = r'D:\shuaji\mac-iso\adapt'
BK      = r'...\work\backup\YOUR_DEVICE_SERIAL-20261217-144319'
```

复用时按自己的目录改；依赖：
- flashkit `TB710FU-flashkit-v0.0.7` 的 `tb` 模块（`sources.EdlSource` / `flash.Writer`）+ Firehose loader；
- `avbtool.py`（AOSP）、`testkey_rsa4096.pem`（AOSP testkey）、`openssl`；
- `pyserial`（uefi_catch_android.py）、`keystone`（attempts 的 ELF 生成）、`paramiko`（ssh_mac.py 不在本仓库）。

关键脚本（作用见根 README 与 docs/02）：

| 脚本 | 作用 |
|---|---|
| `switch_to_b_now.py` | Android→macOS：EDL 设 B active（GPT bits）+ boot LUN2 + 清 misc + reset |
| `switch_to_a.py` | EDL 设 A（rearm） |
| `swap_slot_names.py` | GPT A/B 名字整体互换（LUN4 58 + LUN0 2） |
| `uefi_catch_android.py` | 等 UEFI CDC `TB710FUUEFI001` 串口 → 发 `android` |
| `kit_action.py` | 探测设备状态（9008/android/none） |
| `recover_lun4_gpt.py` | 从 baseline 快照恢复 LUN4 前/后 GPT + 回 odm/vbmeta |
| `flash_autoslot.py` | EDL 写 odm 3 extents + vbmeta_autoslot（读回校验） |
| `build_autoslot_vbmeta.py` | 生成 vbmeta_autoslot（stock descs + 新 init_boot/odm desc + testkey 重签） |
| `build_debug_initboot.py` | 造 init_boot_debug（build.prop 加 ro.debuggable 等） |
| `build_debug_vbmeta.py` | 造 vbmeta_debug（init_boot hash = init_boot_debug 的那版） |
| `mac_resize160.py` | macOS 160 GiB Data |

`attempts/` 是失败的尝试（保留做记录，见 docs/05）：
`build_slotarm_small.py`（第一版读错偏移的 ELF）、`build_slotarm_small2.py`（修好偏移的）、
`build_slotarm_elf.py`、`build_slotarm_initboot.py`、`flash_slotarm2.py`、`build_slotarm2_vbmeta.py`、
`make_slotarm_blobs_current.py`。

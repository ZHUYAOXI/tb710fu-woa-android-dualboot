# TB710FU — 保留的恢复资料（2026-12-20 整理）

> **2026-12-23 注**：本文件是旧版说明（历史文档），其中不少路径/文件已在 12-23 的清理里删除。
> 当前工作区的文件说明请看 `README-文件说明.md`。

清掉了所有研究/临时文件，只留下面这些，用于「刷回原厂」或「重刷 Windows (WoA)」。

## 保留清单

| 路径 | 大小 | 是什么 |
|---|---:|---|
| `_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\` | ~51 GB | HyperOS 刷机工具包（kit，含 runtime/python、edl、firmware、tools；**work 里有下面两样**） |
| ↳ `work\backup\YOUR_DEVICE_SERIAL-20261217-144319\` | 22.26 GB | **原厂系统全量 EDL 备份**（12-17 从原厂 ZUXOS 1.5.04.519 状态备份，118 个文件 + backup.json + GPT） |
| ↳ `work\woa-stage\` | 28.36 GB | **Windows (WoA) 准备好的一键刷机集**（见下） |
| ↳ `work\device\`、`work\woa-fix\` | <0.02 GB | 设备档案（latest.json，脚本要用）与 12-17 的 GPT 修复记录 |
| `tb710fu-woa-direct-20261212\` | 16.11 GB | **WoA 直刷包 2026-12-12**（原始镜像：`images\boot_a.img`、`misc_zero.img`、`super_esp.img`、`win11_userdata.img`；含 README 和 flash 脚本） |
| `TB710FU-WOA-unlockfree\` | 小 | **免解锁刷 WoA 的脚本**：`woa_unlockfree.py`、`sparse_tool.py`、`assets\testkey_*`、README（完整原理/步骤） |
| `TB710FU-WOA-unlockfree-v1.0.zip` | 68 KB | 上面脚本的 zip 版 |
| `windows usb键鼠不能用请下载到平板后执行\tb710fu-usb-host-fix-20261212\` | 小 | **Windows 修复包**：USB 键鼠不能用的修复（FIX_USB.bat / fix_usb.ps1 / tb710batt.*） |
| `TB710FU-USB-Host-Fix-20261212.zip` | 35 KB | 同上 zip |
| `win刷机脚本修复-覆盖原文件\` + `.zip` | 小 | **WoA 直刷脚本修复**（覆盖原文件的 check_env/flash/verify 脚本） |
| `_drivers\` | 小 | fastboot / 9008 驱动安装脚本与 inf（换电脑时用） |
| `_tools\downloads\` | 0.2 GB | 原始下载包：`TB710FU-flashkit-v0.0.7-windows-x64.zip`、`TB710FU-WOA-main.zip`、SHA256SUMS |
| `_tools\tb710fu-hyperos`、`_tools\woa-src` | 8 MB | 两个工具/源码仓库（读文档用） |

## 刷回原厂（ZUXOS 1.5.04.519）

原厂备份在 `_tools\flashkit\...\work\backup\YOUR_DEVICE_SERIAL-20261217-144319\`。
用 flashkit 的 `tb710fu.py`（kit python：`_tools\flashkit\...\runtime\windows-x64\python\python.exe`）：

```
tb710fu.py restore          # 9008：从本机备份写回 boot 链和 super
tb710fu.py restore-stock    # 9008：刷回联想原厂 495（还需要官方 495 线刷包，README 里有下载地址）
```

注意：
- 需要平板在 **9008**；备份仅适用于本机（chip serial YOUR_DEVICE_SERIAL）。
- README 里说 `restore` 写回后要清一次数据才能开机；`restore-stock` 需要用联想官方 495 线刷包（10GB，见 flashkit README 的链接）。
- 备份是 12-17 **原厂状态**（还没做双系统之前）的全量镜像，包括 super(19G) 等。

## 重刷 Windows (WoA)

### 材料
`_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\woa-stage\`：
- `abl_a_cn279.img` — CN 17.0.04.279 ABL（只信 AOSP testkey）
- `vbmeta_a_woa_merged.img` — **合并版 vbmeta_a**（原厂完整描述符 + 当前 `init_boot`(79d530cc) / `odm`(66d77c39) 的 descriptor，boot 链公钥 testkey，testkey 签）
- `boot_a_resign.img` — WoA 的 U-Boot（testkey 重签，rollback 1736035200, loc 3）
- `super_esp.raw` — ESP（285,212,672 字节）
- `userdata.raw` — Windows NTFS 镜像（30,064,771,072 字节 = 28GiB）
- `manifest.json` — 已把 vbmeta_a 那一项改成 `vbmeta_a_woa_merged.img`（原 `vbmeta_a_full.img` 是 12-17 原厂态做的，对不上现在的 init_boot/odm，会 AVB 红字）

### 步骤
1. 平板进 **9008**（9008 驱动在 `_drivers\`）。
2. PowerShell：
   ```powershell
   $env:TB_KIT = 'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64'
   $env:TB_WOA = 'D:\shuaji\tb710fu-woa-direct-20261212'
   $py = "$env:TB_KIT\runtime\windows-x64\python\python.exe"
   & $py D:\shuaji\TB710FU-WOA-unlockfree\woa_unlockfree.py flash --yes
   ```
   （它要 fresh 的 9008 会话；写完 6 个分区会读回校验，然后 reset）
3. 首次启动 Windows 会自动 `diskpart extend filesystem` 把 C: 扩到 **233.9GiB**（`flash` 已先 reshape：删掉 woadata/metadata/rawdump/pstoredump、vbmeta_system 搬到末尾、userdata 扩成 79240..61390813）。
   不再有 `woadata` 这个单独分区，也不需要手动新建卷。（2026-12-19 时的旧布局是 214.5GiB + 18.7GiB woadata；2026-12-20 起的 `flash` 会自动改到新布局。）

### 当前机器的分区表（2026-12-20 起：`flash` 自动 reshape 后的目标布局）
- `super` = 9608..79239（69632 扇区，285 MB，ESP）
- `userdata` = 79240..61390813（61,311,574 扇区，**233.9 GiB**，Windows C:）
- `vbmeta_system_b` = 61390814..61390829、`vbmeta_system_a` = 61390830..61390845（搬到了磁盘末尾，内容/名字/GUID 没变）
- 已删 GPT 项：`woadata`（18.7G）、`metadata`、`rawdump`、`pstoredump`（2026-12-19 时 userdata 是 5105064..61390591 = 214.5 GiB，还有 woadata；2026-12-20 的 `flash` 会自动并成上面这个）
- `unixnu`、`w_esp` 已删除

`woa_unlockfree.py flash` 的 `_reshape_userdata_full()` 会自动做这段 GPT 改造（幂等；已是新布局就跳过），
然后 `userdata.raw` 写到新位置（79240 起）。Windows 首次启动的 `diskpart extend filesystem`
会把 C: 扩满到 233.9 GiB。**不再需要手动「新建简单卷」的 woadata。**

### 踩坑备注
- 若开机红字 “Your device is corrupt...”、fastboot 显示 `slot-unbootable:a: yes`：
  把 LUN4 GPT 里 `boot_a` 的 entry 第 54 字节设成 **0x77**（12-17 woa-fix 同款修法：unbootable=0 / successful=1 / retry·priority 正常），重算 entries CRC + header CRC（主备各一份）再 reset。
  （`woa_unlockfree.py` 的 `_fix_gpt_unbootable` 会把 `_a` 排成 0x74；0x77 是已在真机验证过的值。）
- **写补丁 buffer 一定要写回文件再 `edl ws`**（之前翻车过一次：只改了内存里的 bytearray 忘了写文件，写出去的是原文件）。
- USB 中途 I/O Error / Pipe Error 会中断写入并让设备掉线：换 USB 口/线后重来；若 userdata 被中断，重写 `userdata.raw` 即可（其它 5 个分区已写好）。

## 已删除（不需要了）
`_work`、`_research`、`_logs`、`out`、`tb710fu-dualboot`（已发 GitHub 的双系统项目本地副本）、`TB710FU-WOA-repo`、`_backup_before_script_fix`、`_diag`、`%SystemDrive%`、`TB710FU-BT-Diag.zip`、`_armadaos_*`/`_hyperos_*` 文档、`刷机状态与方案说明.md`、`_tools` 下的散乱工作脚本、`_tools\verify_boot`、`_tools\__pycache__`、flashkit 的 `work\woa-write`（11.4GB 读回缓存）。

清理后 D 盘空闲约 114 GB。

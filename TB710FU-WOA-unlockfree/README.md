# TB710FU 免解锁刷 Windows 11 ARM64（WoA）

<p align="center">
  <b>⚡ 免解锁 —— Bootloader 保持锁定（<code>unlocked: no</code>），就能刷入并启动 Windows 11 ARM64</b>
</p>

<p align="center">
  <img alt="Bootloader" src="https://img.shields.io/badge/Bootloader-Still%20Locked-critical">
  <img alt="Windows" src="https://img.shields.io/badge/Windows-11%20ARM64%20%2F%20WoA-0078D6">
  <img alt="Device" src="https://img.shields.io/badge/Device-TB710FU%20%2F%20SM8650-brightgreen">
  <img alt="Tested" src="https://img.shields.io/badge/Tested-ZUXOS%201.5.04.519%20%2F%208%2B256-success">
  <img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-green">
</p>

面向 **联想小新 Pad Pro GT（TB710FU / 骁龙 8 Gen 3 / SM8650，六核版）** 的 **免解锁 WoA 刷机流程 + 可复用脚本**。

实测成功：`ZUXOS 1.5.04.519`（Android 16），`SM8650_8+256_61`（8GB+256GB），
`hwboardid: SM8650_8+256_61`，`unlocked: no`。

> 本仓库是社区折腾记录，**不是联想或原项目作者的官方支持**；按“风险声明”自行承担风险。
> 刷机前先读完全文并做好 9008 全量备份。

---

## 这是什么

`deinthoedoka/TB710FU-WOA` 的直刷流程要求 **Bootloader 已解锁**。本仓库给出的是把它改成
**免解锁（BL 仍然锁定）** 也能刷通并启动 Windows 11 ARM64 的方法：不需要官方解锁申请，也不用 `sn.img`。
全程通过 **9008（EDL）** 写入一条信任 AOSP 公开测试密钥（`testkey_rsa4096`）的启动链：

```
原厂 XBL
  └─ abl_a  = CN 17.0.04.279 ABL（只信任 AOSP testkey_rsa4096）
      └─ vbmeta_a = 原厂完整 23 个描述符（3 链 + 13 prop + 3 hash + 4 hashtree），
                    只把 boot 链公钥换成 testkey，再整份用 testkey 重签
          └─ boot_a = WoA 原来的 U-Boot 用 testkey 重签
                      （同 salt/属性，rollback_index=1736035200，rollback_index_location=3）
              └─ U-Boot (woa_prep) → Mu-Silicium UEFI → Windows 11 ARM64
```

`woa_prep` 在 U-Boot 里会把 GPT 的 `super`/`userdata` 类型改成 ESP / Basic Data，
并刷新 A/B 槽成功标志与重试计数；之后每次正常开机都会走同一条链。

## ⚡ 免解锁的特点

- **Bootloader 始终锁定**：`fastboot getvar unlocked` → `no`。没有官方解锁流程，不用 `sn.img`，不用解 BL。
- **AVB 校验通过**：用的是 AOSP `testkey_rsa4096`（AOSP 公开测试密钥），不是破解或关校验。
  CN 279 的 ABL 只信任 testkey，vbmeta/boot 也用同一把密钥重签。
- **实测成功、可复现**：从 519 底包成功进 Windows；`build` 生成的 6 个镜像哈希与当时成功写入的一致。
- **脚本化**：`enter → check → backup → build → flash`，每个分区写完都**读回比对**，写前校验设备芯片序列号/槽位/边界。
- **不碰唯一数据分区**：只写 `abl_a`、`vbmeta_a`、`boot_a`、`misc`、`super`、`userdata`；
  `persist / modemst1 / modemst2 / fsg / fsc / devinfo / frp / keystore / ssd` 等一律不动。
- **可救**：9008 全量备份（22.3 GiB）；失败后能再进 9008；脚本会自动清掉 `slot-unbootable` 再重试。
- **坑点已经写进脚本/文档**：
  - “最小 vbmeta”会红警告失败 → 必须用原厂完整描述符布局 + boot location 3；
  - `unlocked:no` 下 `fastboot flash / set_active / boot` 全被拒 → 只能走 9008；
  - 系统坏掉进不了 9008 时，**fastboot 里一直按住 音量＋ + `fastboot reboot`** 可进 9008（本脚本 `enter` 已内置）；
  - 外接 USB 鼠标不认的已知修复（`tb710batt` 补丁）也已附带。

## 文件说明

| 文件 | 说明 |
|---|---|
| `woa_unlockfree.py` | 主脚本：`status / enter / check / backup / build / flash` |
| `sparse_tool.py` | Android sparse 展开器（`super_esp` → 272 MiB；`win11_userdata` → 28 GiB） |
| `avbtool.py` | AOSP avbtool（原文件头为 MIT 式许可文本，版权归 AOSP；用于 vbmeta/boot 重签） |
| `testkey_rsa4096.pem` / `.bin` | AOSP testkey_rsa4096 私钥/公钥（公开测试密钥） |
| `TB710FU-USB-Host-Fix-20261212.zip` | 可选：外接 USB 键鼠/Hub 不认的已知修复（`tb710batt` 补丁，来自原 WoA 包） |
| `README.md` / `CREDITS.md` | 本文 / 详细致谢与许可 |
| `LICENSE` | MIT License（本仓库文档与脚本的许可） |

> 镜像（17 GB）不在仓库里：GitHub 不适合放这么大的文件，见下面下载链接。

## 下载

| 需要的东西 | 地址 |
|---|---|
| **WoA 镜像**（`tb710fu-woa-direct-20261212.7z`，17 GB） | 夸克网盘：**https://pan.quark.cn/s/715d679cdd2e** （作者分享；解压后应得到 `tb710fu-woa-direct-20261212/`） |
| **HyperOS flashkit v0.0.7 windows-x64**（约 200 MB，提供 Python+edl 运行时、CN279 ABL、9008 loader、Zadig） | https://github.com/lich-wang/tb710fu-hyperos/releases/download/v0.0.7/TB710FU-flashkit-v0.0.7-windows-x64.zip |
| 本仓库 | 直接下载 / `git clone https://github.com/ZHUYAOXI/TB710FU-WOA-unlockfree` |
| platform-tools（adb） | Android SDK 的 `platform-tools`，放到 `<KIT>\runtime\windows-x64\platform-tools\` |

本仓库**只包含流程、脚本与致谢**，不包含 WoA 镜像；镜像来自 `deinthoedoka/TB710FU-WOA`，见“致谢”。

## 快速开始（TL;DR）

1. 解压 kit、WoA 包、本仓库到 `D:\TB710FU\` 下（路径不要有 `!`）。
2. 用 kit 的 Zadig 给 `VID 05C6 PID 9008` 装 WinUSB 驱动；platform-tools 放到 kit 的 runtime 下。
3. 平板进 Android，开 USB 调试并授权；然后：

```powershell
cd D:\TB710FU
$env:TB_KIT = "D:\TB710FU\TB710FU-flashkit-v0.0.7-windows-x64"
$env:TB_WOA = "D:\TB710FU\tb710fu-woa-direct-20261212"
$PY = "$env:TB_KIT\runtime\windows-x64\python\python.exe"
$S  = "D:\TB710FU\TB710FU-WOA-unlockfree\woa_unlockfree.py"
$env:PYTHONUTF8 = "1"; $env:PYTHONIOENCODING = "utf-8"

& $PY $S status        # 应为 android
& $PY $S enter         # adb reboot edl → 9008
& $PY $S check         # 只读检查：ok=True、testkey: needs_abl
& $PY $S enter
& $PY $S backup        # 全量只读备份（约 14 分钟 / 22 GiB）
& $PY $S enter
& $PY $S build         # 生成 6 个待写镜像 + manifest（不连平板）
& $PY $S enter
& $PY $S flash         # 输入大写 FLASH 确认；写完读回、自动复位
```

4. 等 10–25 分钟让 Windows 首次启动（自动跳过 OOBE、`Administrator` 空密码登录、扩 C 盘、装 14 项驱动、自动重启一次）。

> 每次 `check / backup / flash` 结束都会复位回 Android 或 fastboot；下一次前都要重新 `enter`。
> 脚本的 `enter` 在 Android 下自动 `adb reboot edl`；在 fastboot 下会提示“按住音量＋后回车”，再发 `fastboot reboot`。

## 详细步骤与原理

### 0. 风险（务必读）

- **仅限 TB710FU（小新 Pad Pro GT）**，不要刷到别的机型。
- 需 Windows 10/11 x64 PC、可靠数据线、直连主板 USB 口；电量 ≥ 50%。
- 会**清空 Android 系统和 userdata**，不可恢复；先备份个人数据。
- 会替换 `abl_a / vbmeta_a / boot_a`，写 `misc / super / userdata`；**绝不触碰**唯一数据分区。
- BL 仍是锁定的：`fastboot flash / set_active` 都会被拒；以后改启动相关只能走 9008。
- 不要接受系统 OTA、不要用会改 boot/vbmeta 的工具（Windows 镜像已禁用 Windows Update）。
- **只在 ZUXOS 1.5.04.519 / 8+256 上验证**；其它底包脚本会用你机器原厂 vbmeta 描述符/回滚索引自动适配，但未验证。

### 1. 准备（文件与目录）

```
D:\TB710FU\
  TB710FU-flashkit-v0.0.7-windows-x64\   ← 解压 kit
  tb710fu-woa-direct-20261212\           ← WoA 直刷包（从上面的夸克链接下载解压）
  TB710FU-WOA-unlockfree\                ← 本仓库（或自己取个目录名）
```

- WoA 这个版本必须固定（脚本会校验 4 个镜像 SHA256，硬编码在 `woa_unlockfree.py` 的 `WOA_IMAGES`）。
- kit 的 `runtime\windows-x64\platform-tools\adb.exe` 要存在（没有就放 Android SDK platform-tools 或运行 kit 的 `flash-windows.cmd → e 环境检查`）。
- 9008 驱动：`<KIT>\runtime\windows-x64\zadig\zadig-2.9.exe` → Options → List All Devices →
  选 `QUSB_BULK_CID... (VID 05C6 PID 9008)` → WinUSB → Replace Driver。

### 2. `enter` → 9008

平板正常开机 → 打开 USB 调试并允许电脑 → `& $PY $S enter` → 自动 `adb reboot edl`。
之后屏幕是黑的，正常。`status` 应显示 9008。

### 3. `check`（只读）

打印设备档案、ABL 公钥、回滚索引、super 布局，保存 `<KIT>\work\device\latest.json`。
看到 `testkey: needs_abl`（或 `trusted`）、`ok: True` 才继续。**`ok` 不为 True 就停下。**

### 4. `backup`（只读全量，14 分钟）

生成 `<KIT>\work\backup\<芯片序列号>-<时间>\`（22 GiB，含 GPT、唯一数据分区等）。
**请把这个目录另存一份到别的磁盘**。没有备份不要继续。

### 5. `build`（不连平板）

校验 WoA 4 个镜像 → 核对备份 → 生成 `<KIT>\work\woa-stage\`：
`abl_a_cn279.img`、`vbmeta_a_full.img`、`boot_a_resign.img`、`super_esp.raw`、`userdata.raw`、`manifest.json`。
首次约 2–4 分钟（sparse 展开 + 算哈希）。

本机实测（也是当时成功写入的哈希）：

| 镜像 | 大小 | SHA256 |
|---|---|---|
| abl_a | 1,048,576 | `6cfa16e65c2dadd0f…` |
| vbmeta_a | 65,536 | `8bbd8e648c73eec50…` |
| boot_a | 100,663,296 | `1e4d5936e434a0a33…` |
| misc | 1,048,576 | `30e14955ebf135226…` |
| super | 285,212,672 | `f6a7ab6dcbade2a2a…` |
| userdata | 30,064,771,072 | `0c85d9db310e2c992…` |

### 6. `flash`（9008）

先列 6 个分区的位置/大小/SHA256 → 输入大写 `FLASH` 确认 → 逐分区写入并读回比对 → 自动复位。
若之前失败留下 `slot-unbootable:a=yes`，脚本会自动按 `woa_prep` 规则清掉并重算 GPT CRC。
写入期间**不要拔线、不要按平板**。中途失败：留在 9008；重新 `enter` 后再 `flash`。

### 7. 首次启动

黑屏/没 USB 一阵子正常；首次自动：跳过 OOBE → `Administrator`（空密码）登录 →
`diskpart extend filesystem` 扩 C 盘 → 装 14 项驱动 → **自动重启一次** → 回桌面。
之后正常开关机即可（U-Boot 每次启动刷新 A/B 槽状态）。建议给 Administrator 设密码。


## 失败排查
| 现象 | 处理 |
|---|---|
| 复位后 30 秒回 fastboot、红警告 | 用了“最小 vbmeta”才会这样。本脚本生成的完整描述符 vbmeta + location 3 的 boot 才对。重新 `enter` → `flash`（脚本会清 `unbootable`）。 |
| 进不了 9008（关机+音量＋插线没反应） | 在 fastboot 下：**一直按住 音量＋**，电脑执行 `fastboot reboot`；重启时 XBL 读到音量＋就进 9008。本脚本 `enter` 内置（提示按住后回车）。不要按音量−（U-Boot 菜单键）。 |
| `sahara` 空 / 读不到芯片序列号 | 不是全新的 9008 会话。复位后重新 `enter`，马上 `flash`。 |
| 找不到 adb | `<KIT>\runtime\windows-x64\platform-tools\adb.exe` 缺失，见上。 |
| 9008 是未知设备/没驱动 | Zadig 绑 WinUSB。 |
| 首次启动很久/重启一次 | 正常（装驱动+扩 C 盘），等 10–25 分钟。 |
| USB 键盘能用、鼠标不认 / Hub 不认 | 用 `TB710FU-USB-Host-Fix-20261212.zip`：拷到平板完整解压，运行 `FIX_USB.bat`，按提示 `Y` 重启。 |
| 蓝牙耳机带麦/通话不行 | 驱动只支持 Classic+BLE+A2DP；**不支持 SCO/HFP**。 |
| 相机黑屏、`tb710_cam_stream.log` 是 `RUN_FAIL` / `frames=0` | 8GB 机型内存碎片化，相机驱动拿不到 4MB 连续 DMA 内存。换用提前预分配的 `tb710cam` 1.0.13.3，并按下文设好虚拟内存。 |
| 装新版相机驱动后卡死 | 8GB 机型内存吃紧：把虚拟内存（页面文件）设为**初始 4096 MB、最大 8192 MB** 后恢复正常。 |
| 手写笔没压感/笔键 | 原镜像的 `tb710touch` 1.0.0.1 只有触控 HID；换用带主动笔支持的 `tb710touch` 1.0.0.6（见下文实测）。 |
| 手写笔蓝牙搜不到 | 能写字就不需要蓝牙（笔迹/压感走屏内 HID）。Type-C 的 Lenovo Tab Pen Plus 要按住笔键约 8 秒到白灯闪烁才进入配对模式；蓝牙只用于笔身快捷键/固件升级等。 |
| 看视频时不调用 GPU、任务管理器 GPU 占用很低 | 旧 GPU 驱动 1.0.6.0 + 没有 QcomIris，Edge 会回退到 CPU 软解。本次升级 GPU KMD 到 1.0.17.9、D3D11 UMD 到 v1.8.1，并安装 QcomIris 2.6.4.0 + MFT + VPU 固件（见下文实测）。 |
| 睡眠唤醒后没声音、电量百分比不更新 | 现代待机唤醒后 ADSP GLINK 断链。旧 `tb710batt` 1.0.0.15 无法重新握手；升级到 `tb710batt` 1.0.0.18（上游 1.0.0.17 的 GLINK 修复 + 本地 0xD1 修复）并重启（见下文实测）。 |
| 其它 | 原装 Pogo 键盘、USB-C DP 投屏、指纹、蜂窝/GPS（Wi-Fi 版）项目本身不支持。 |

## 已知限制（来自项目 README）

- 原装 Pogo 键盘：未适配；USB-C 外接 DP 投屏：未启用；指纹：无驱动；蜂窝/GPS：本机为 Wi-Fi 版。
- 蓝牙：Classic + BLE + A2DP；暂不支持 SCO/HFP 通话。
- 驱动用测试签名（`CN=TB710FU-WOA-TestSign`），BCD 已开 `testsigning`/`nointegritychecks`。
- 不要关闭 testsigning / 开启完整性校验 / 接受 OTA。

## 本次实测记录 / 为什么是这个结果

- 第一次尝试（最小 vbmeta：只有 boot 链 + dtbo/init_boot/vendor_boot hash，boot 还是 location 0）：
  ABL 红警告、`slot-unbootable:a` 变 yes、退回 fastboot；`super` 类型仍是 raw（`woa_prep` 没跑）→ 说明是 ABV 校验没过。
- 第二次：① 照抄原厂全部 23 个描述符的 vbmeta（仅 boot 链公钥→testkey、testkey 重签）；
  ② WoA boot 用 testkey 重签、rollback 1736035200、rollback_index_location=3；
  ③ 恢复/修好 GPT 的槽位属性（`boot_a` byte54 `0xf7`→`0x77`，重算 CRC）。
  → 复位后没有再回 fastboot，成功进 U-Boot → UEFI → Windows。
- 实测机器：`ZUXOS 1.5.04.519 (Android 16)`、`SM8650_8+256_61`（8+256）、HWID `003050e100400000`。
  官方 README 说 12+256 验证过；这次也验证了 **8+256**。
- 最终写入见上面 `build` 哈希表；BL 仍 `unlocked:no`。

## 后续驱动修复实测（2026-12-17～18，8GB 机型）

刷完机后，这台 8GB 机器又遇到了相机、GPU/视频硬解、手写笔，以及睡眠唤醒后没声音/电量不更新的问题，实测处理如下（相关驱动均为本地按源码重新编译 + 测试证书签名，作者遇到的问题已修复，相关修复包在右方下载。）：

### 相机黑屏 → `tb710cam` 1.0.13.3 + 虚拟内存 4–8 GB

- 原镜像自带 `tb710cam` 1.0.8.0；打开相机黑屏，`C:\Users\Public\tb710_cam_stream.log` 只有 `RUN_FAIL ... csid_ver=0 ... frames=0`。升到上游 PR #1 的 1.0.12.4 后同样失败。
- 加日志后确认 RPMh 供电、CAMCC/GCC 时钟、三颗传感器探测都正常；失败点在 `MmAllocateContiguousMemorySpecifyCache()` 申请每块 4,120,576 字节（约 3.93 MiB）的物理连续 DMA 缓冲返回 NULL。8GB 内存碎片化时 4MiB/2MiB 申请失败，1MiB 可成功。
- 修复：基于上游 1.0.12.4 源码，在 `CamDeviceStart()` 中提前调用 `CamEnsureSharedDma()`，开机设备启动时先把共享 DMA 缓冲预留好（不等到第一次打开相机）；版本改为 1.0.13.3，用测试证书签名安装为 `oem22.inf`。重启后日志出现 `[RUN_OK] ... frames=...`、`[STOP] ... frames=184`，前/后摄均可出图。
- **重要实测补充**：装好这个新相机驱动后曾出现**卡死**；当时判断是 8GB 内存不够，把 Windows 虚拟内存（页面文件）设为**初始 4096 MB、最大 8192 MB**（`C:\pagefile.sys 4096 8192`）后恢复正常。8GB 机型建议先设好虚拟内存再装/用新相机驱动；这条因果来自实机观察，具体内存分配机制未进一步分析。

### GPU / 视频硬解 → `Adreno750` 1.0.17.9 + D3D11 UMD v1.8.1 + QcomIris 2.6.4.0

**原始状态。** 原镜像的 Adreno 750 驱动包是 `1.0.6.0`，D3D11 UMD 也是旧版，系统里没有 QcomIris。用 Edge 播放本地 H.264 时，`edge://media-internals` 会先选 `D3D11VideoDecoder`，随后报错并回退到 `FFmpegVideoDecoder`（`kIsPlatformVideoDecoder=false`）——有画面，但解码是 CPU 软解，GPU 只负责桌面合成/显示。

**1）GPU KMD：1.0.6.0 → 1.0.17.9。** 源码取上游 `main`（`eb676637`，即 PR #1 合并后的 1.0.17.8，含显示/高刷/S4 等修复），再应用 **[PR #2](https://github.com/deinthoedoka/TB710FU-WOA/pull/2)**（作者 `hkxgithub`，head `b19295a8`；截至本次写入仍未合并）的三个文件：`eng.c`（`EngPreemptNode()` 抢占时清除该 node 跨优先级队列的旧 fence；`DequeueHighestPrioLocked()` 对同一 WDDM node 强制 FIFO）、`ddi.c`（`CompleteFenceEx()` 加通知自旋锁；`TgSubmitCommandVirtual()` 补队列深度保护）、`Adreno750.inf`（`DriverVer=12/17/2026,1.0.17.9`）。逐 hunk 应用后，三个文件的 Git blob 哈希与 PR 一致。用 clang 23 + lld-link 对 WDK 10.0.26100 ARM64 编译，测试证书签名并生成 `.cat`，`pnputil /add-driver ... /install` 安装为 `oem4.inf`；重启后 `Win32_VideoController.DriverVersion` 为 `1.0.17.9`，GPU 正常启动。

**2）D3D11 UMD：升级到 v1.8.1。** 只有新 KMD 还不够：旧 64 位 `adreno740_d3d11umd.dll` 能让 Edge 选中 `D3D11VideoDecoder`，但随后报 `Insufficient quant buffer size` 并回退到 FFmpeg。换用 SharkyWoA-sheng v1.8.1 发布包中的 64/32 位 D3D11 UMD（x86 的 SHA256 `7e35134d…` 与上游硬解补丁 05 的 v1.8.1 版本一致），用本机测试证书重签后替换 `C:\Windows\System32\adreno740_d3d11umd.dll` 与 `SysWOW64\adreno740_d3d11umd_x86.dll`。64 位文件当时被 dwm 等进程占用，是通过重启时的文件替换完成的。之后 Edge 的 D3D11VA 硬解不再回退。

**3）安装 QcomIris VPU 3.3 硬解栈。** 用上游 `drivers/tb710iris`（SM8650 适配，基于 SharkyWoA/QcomIris 基线 `4e40ea7c817b`）编译 `QcomIris.sys`（包版本 2.6.4.0）；用 QcomIris 的 `mft/WinQcomIrisMft.c` + `llvm-mingw` 编译 ARM64X 和 x86 两枚 MFT；KMD、MFT 全部用 `CN=TB710FU-WOA-TestSign` 签名。创建 `ROOT\QCOMIRIS` 根设备（枚举为 `ROOT\MEDIA\0001`），安装为 `oem7.inf`，`regsvr32` 注册 64/32 位 MFT。固件使用 TB710FU 对应的 `vpu33_4v.mbn`（2,339,528 B，SHA256 `8e15610b…`，取自 [SpendyYT/linux-firmware-tb710fu](https://github.com/SpendyYT/linux-firmware-tb710fu) 的 `qcom/sm8650/xiaoxin/gt/vpu33_4v.mbn`），部署到 `C:\Windows\System32\drivers\tb710iris\vpu33_4v.mbn`。

**必须重启。** 安装后在已运行的系统里重启 QcomIris 设备时，申请 4 MiB 的 1 MiB 对齐连续 UC 内存失败（`IRIS_UC: alloc failed`）；重启整机后，驱动在启动阶段成功拿到连续内存，`GET_INFO state=2 init_rc=0 fw_rc=0`，固件 `video-firmware.3.4-aca23f18…` 加载成功。日志中的 `IRIS_IRQ_CONNECT=0xC0000001 poll_mode=1` 是因为 `ROOT\QCOMIRIS` 没有 ACPI SPI 中断资源，驱动改用轮询模式，硬解仍能工作。

**4）启用硬解。** 全局环境变量：`ADRENO_D3D11_VIDEO_ENABLE_IRIS_DECODE=1`、`ADRENO_D3D11_VIDEO_ENABLE_AV1_DXVA=1`、`ADRENO_D3D11_VIDEO_ZC=0`、`MOZ_GFX_SPOOF_DRIVER_VERSION=31.0.128.0`；Edge/Chrome 策略：`HardwareAccelerationModeEnabled=1`、`RendererCodeIntegrityEnabled=0`；并给 UMD 与 MFT 的 DLL 授予 AppContainer 读取/执行权限。重启后生效。

**验证结果。**

- `verify_iris.ps1`：`GET_INFO state=2 init_rc=0 fw_rc=0`；`OPEN_SESSION ok=True`；`DECODE_H264 ok=True ... out=128x128 ... nonzero=24576 ... frames=1`。
- Edge 159 播放本地 H.264（620×438，H.264 Main）：`edge://media-internals` 最终为 `kVideoDecoderName="D3D11VideoDecoder"`、`kIsPlatformVideoDecoder=true`，且没有 fallback；同时 `C:\Users\Public\tb710_iris.log` 出现 `IRIS_OPEN ... 620x438`、`624x448` 和 `IRIS_CORE_DEINIT: idle power-off ok`。这说明 H.264 确实走了 Adreno/VPU 硬件解码，空闲后会自动断电。
- 任务管理器里没有「Video Decode」引擎并不代表没硬解：这套 WDDM 驱动只暴露 3D/Copy 引擎，VPU 是独立的 QcomIris 设备。判断是否硬解请看 `edge://media-internals`（`D3D11VideoDecoder`）或 `C:\Users\Public\tb710_iris.log`（`IRIS_OPEN`）。

**注意。** GPU KMD/UMD 与 QcomIris/MFT 都是本地编译、测试证书签名，未随本仓库分发；PR #2 目前仍是 open 状态。64 位 D3D11 UMD 用的是 SharkyWoA-sheng v1.8.1 发布版，未应用上游补丁 05 中针对 Firefox 的 ConditionPass 二进制补丁（本次验证用的是 Edge）；电池驱动后来升级到 `tb710batt` 1.0.0.18（见下节），蓝牙/WLAN 驱动仍未改。

### 手写笔（主动笔） → `tb710touch` 1.0.0.6 主动笔支持（感谢 DrrrrrrZM 提供驱动源码）

- **特别感谢 [DrrrrrrZM](https://github.com/DrrrrrrZM) 提供主动笔驱动源码。** 本机使用的是其 fork [`DrrrrrrZM/TB710FU-WOA`](https://github.com/DrrrrrrZM/TB710FU-WOA) 的 [`touch-active-pen` 分支](https://github.com/DrrrrrrZM/TB710FU-WOA/tree/touch-active-pen)（commit `59c63a38`，v1.0.0.6；截至 2026-12-17 尚未合并到上游；后由作者提交为上游 PR #3）。
- 原镜像的 `tb710touch` 1.0.0.1 的 HID 只声明触控，主动笔只能基本书写，没有压感/笔键。
- 采用 [DrrrrrrZM/TB710FU-WOA](https://github.com/DrrrrrrZM/TB710FU-WOA) 的 [`touch-active-pen` 分支](https://github.com/DrrrrrrZM/TB710FU-WOA/tree/touch-active-pen)（commit `59c63a38`，v1.0.0.6；截至 2026-12-17 尚未合并到上游）：固件加载后发送 NT36532 主动笔使能命令（`0x7B` / `0x01`），新增 HID Pen 集合（Report ID 4：笔尖、In Range、侧键、橡皮、X/Y、压感、扫描时间），解析触控帧 `pt[66..79]` 的笔数据，并在离开范围/休眠/固件重载时补发抬笔释放报告。主机端解析自检 `test_pen_parse` 与 `test_touch_sync` 全部通过。
- 源码仓库不含 `nvt_fw_blob.h`：从旧版已安装的 `C:\Windows\System32\drivers\tb710touch.sys` 偏移 `0x51B0` 提取 `0x36208` 字节（221,704 B，SHA256 `b24d5d83…`）NT36532 固件，生成 `nvt_fw_blob.h` 后编译。签名安装为 `oem23.inf` 后，设备名变为 `Novatek NT36532 Multi-Touch Screen + Active Pen (TB710FU)`，Windows 枚举出“符合 HID 标准的手写笔”，`C:\Windows\tb710touch.log` 显示 `NT36532 OK ... pen=1`，实测可以正常写字，触摸也正常。
- **蓝牙不是必需的**：写字、压感走屏内触控芯片的 HID 报告，不连蓝牙也能用；蓝牙只用于笔身按键快捷功能、固件升级等。Type-C 充电的 Lenovo Tab Pen Plus 类手写笔，需要按住笔键约 8 秒直到指示灯白色闪烁才进入配对模式——蓝牙列表里搜不到它不影响在屏幕上正常书写。

### 睡眠唤醒后没声音、电量不更新 + 电池回调 0xD1 → `tb710batt` 1.0.0.15 → 1.0.0.18

- **现象（睡眠）。** 亮屏使用一段时间后，平板在 15:50–15:53 进入现代待机（Modern Standby / S0ix）并唤醒；之后 Edge 看视频没有声音，任务栏电量百分比停住不降。当时 `C:\Windows\tb710batt.log` 持续刷 `GLINK: send fail ch=0`；`C:\Windows\tb710audio.log` 报 `[GPR] ioctl failed st=0xc00000b5`、`GRAPH_OPEN failed`、`TDM PRM core/clk ... FAIL`；WMI 的 `EstimatedChargeRemaining` 也变为空，说明 ADSP 的 GLINK 通道已经失联，不是简单的音量/静音或浏览器问题。
- **定位（GLINK）。** 重启音频设备（`ROOT\MEDIA\0000`）没有用；重启电池设备（`ROOT\BATTERY\0000`）后日志显示 `GLINK: initial handshake did not complete`，旧驱动仍无法和 ADSP 重新握手。只有重启整机才能恢复。旧镜像里是 `tb710batt` 1.0.0.15；上游 `main` 已在 PR #1 中升级到 **1.0.0.17**，增加 S4 休眠/恢复的 GLINK re-sync、GLINK VERSION reset 检测与电源状态处理。
- **1.0.0.17 首次修复。** 基于上游 `drivers/tb710batt` 1.0.0.17 源码，用 clang 23 + lld-link + WDK 10.0.26100 重新编译 `tb710batt.sys`（需要 `battc.lib`、`hal.lib` 与 `IoCreateDeviceSecure` 导入）；测试证书签名后运行 `install_batt.ps1`，安装为 `oem16.inf`。重启后 `TB710BATT v1.0.0.17 started`，电量读数恢复且正常下降（68% → …），`tb710audio.log` 恢复 `Stream STARTED` 和 `TDM PRM ... ok`，声音恢复。音频驱动仍是 1.1.1.0，没有换版本。
- **16:33 的 0xD1（1.0.0.17 暴露的旧 bug）。** 1.0.0.17 下运行约 23 分钟后蓝屏：`0x000000d1 (ffff8b068d46abe8, 2, 1, fffff80352b6ac60)`，WER 指向 `tb710batt.sys`。WinDbg `cdb` 给出 `IP_IN_PAGED_CODE: tb710batt+ac60`、指令 `str w8,[x20]`；对应 `TbBattQueryStatus`：它先 `KeAcquireSpinLockRaiseToDpc` 把 IRQL 提到 2，然后直接写调用方传入的 `PBATTERY_STATUS` 缓冲区。WDK 文档规定该回调在 **PASSIVE_LEVEL** 调用；该缓冲区可在分页内存中，页被换出时在 IRQL 2 下写它就触发 0xD1。**这并非 1.0.0.17 新回归**：旧 1.0.0.15 在 13:34 的 D1（`121826-41859-01.dmp`）是同一函数、同一条 `str w8,[x20]`（`tb710batt+0xa654`）。因此不能回滚到 1.0.0.15。
- **1.0.0.18 修复。** 在 1.0.0.17 源码上只改回调的锁内顺序：`TbBattQueryStatus` 在自旋锁内把 4 个字段复制到栈上局部 `BATTERY_STATUS`，`KeReleaseSpinLock` 之后才 `*BatteryStatus = local`；`TbBattSetStatusNotify` 改为加锁前读取 `BATTERY_NOTIFY`。反汇编确认 `KeReleaseSpinLock` 之后的 `stp w21,w24,[x20]` / `stp w22,w23,[x20,#8]` 才写调用方缓冲区；`DriverVer=12/18/2026,1.0.0.18`。本地补丁见桌面交付包电池组件内的 `D1-FIX.patch` / `D1_ANALYSIS.md`，未上游提交。
- **1.0.0.18 验证。** 安装为 `oem17.inf` 并重启（17:32）；日志首行 `TB710BATT v1.0.0.18 started`，安装文件 SHA256 `BFF776FD…`，`Win32_Battery` 读数正常（46%），GLINK 握手正常；连续 **1200 次** `Get-CimInstance Win32_Battery` 查询全部成功（约 49 s），未产生新 minidump（最新仍是 16:33 的 `121826-36968-01.dmp`）。静态反汇编与运行时查询都确认进入修复路径。
- **仍需观察。** 1.0.0.17 的 S0ix/GLINK 唤醒恢复只做过一次重启后验证，尚未多轮睡眠/唤醒压测；1.0.0.18 未改 GLINK 逻辑。如果再次出现“电量不动 + 没声音”，可先重启恢复；长期方案仍是继续排查 S0ix 的 GLINK 复位，或在修复前避免睡眠/合盖待机。

## 致谢与资源来源 ⭐

**特别感谢：**

1. **[ArmadaOS-Freedom/armadaos-freedom](https://github.com/ArmadaOS-Freedom/armadaos-freedom) ——
   免解锁刷机思路提供**：利用测试密钥启动链 / EDL 9008 让 Bootloader 保持锁定也能启动自定义系统的思路来源。
2. **[deinthoedoka/TB710FU-WOA](https://github.com/deinthoedoka/TB710FU-WOA) —— 本项目主要参考项目**：
   本仓库用的 WoA 2026-12-12 直刷包（`boot_a.img` / `misc_zero.img` / `super_esp.img` / `win11_userdata.img`）、
   U-Boot/UEFI/驱动与 README 结构都来自这个项目。原项目的直刷流程要求已解锁 BL；
   本仓库只是把它改成了 **免解锁** 的 9008 方案。
3. **[DrrrrrrZM](https://github.com/DrrrrrrZM) —— 手写笔（主动笔）驱动源码提供者**：
   提供了 `tb710touch` 1.0.0.6 的主动笔 HID 支持（fork `touch-active-pen`，commit `59c63a38`），
   让 TB710FU 的压感/笔键/橡皮功能得以落地。详见上文手写笔实测。

**还要感谢：**

- **[lich-wang/tb710fu-hyperos](https://github.com/lich-wang/tb710fu-hyperos)**：9008 工具链
  （Python + bkerler/edl 运行时、`check`/`backup`/`Writer`、`docs/boot-chain.md`）、CN 17.0.04.279 的 ABL、
  `xbl_s_devprg_ns.melf` 9008 loader —— 本脚本直接复用了这个 kit 的 `tb` 模块与 runtime。
- **AOSP `avbtool` / `testkey_rsa4096`**：AVB hash footer 重签与公开测试密钥（`avbtool.py` 原文件头保留）。
- **[WASDDestroy 的 TB710FU 文档](https://wasddestroy.site/tb710fu-doc/)**：9008 按键、`sn.img`/frp 细节等调研。
- **[hkxgithub](https://github.com/hkxgithub)**：上游 [PR #2](https://github.com/deinthoedoka/TB710FU-WOA/pull/2) 的 GPU `0x119` fence 竞态修复；**[Minanol](https://github.com/Minanol)**：上游 [PR #1](https://github.com/deinthoedoka/TB710FU-WOA/pull/1) 的 GPU/显示/休眠等基线修复。
- **[SharkyWoA/QcomIris](https://github.com/SharkyWoA/QcomIris)**、**[SharkyWoA/Adreno740-D3D11-DXVK](https://github.com/SharkyWoA/Adreno740-D3D11-DXVK)**、**[SharkyWoA/SharkyWoA-sheng](https://github.com/SharkyWoA/SharkyWoA-sheng)**、**[SharkyWoA/SM8550Kit](https://github.com/SharkyWoA/SM8550Kit)**：Iris VPU/MFT 基线、D3D11 v1.8.1 UMD 与构建头文件。
- **[SpendyYT/linux-firmware-tb710fu](https://github.com/SpendyYT/linux-firmware-tb710fu)**：本次使用的 TB710FU `vpu33_4v.mbn` 固件（也可从原厂固件/本机备份提取）。
- 以及 WoA 项目 `CREDITS.md` 里列出的上游：U-Boot、Project-Silicium/Mu-Silicium、Project Mu、Mesa、SharkyWoA 等。

> 使用、转载或二次分发本仓库的文档/脚本时，请保留以上出处与链接。
> 更多许可信息见 [CREDITS.md](CREDITS.md)。

## 风险声明

- 本项目只是社区技术记录，**不提供任何明示或暗示的担保**；刷机可能变砖、丢数据、影响保修。
- **先备份**（9008 全量备份 + 自己拷走重要数据）；没有备份不要动手。
- 仅用于你自己的设备。请遵守当地法律与联想/各上游项目的许可条款。
- 本仓库的文档/脚本采用 **MIT License**（见 [LICENSE](LICENSE)）。
- 第三方文件保留各自许可：`avbtool.py` 来自 AOSP（文件头为 MIT 式许可文本）；`testkey_rsa4096` 来自 AOSP。
  上游项目（TB710FU-WOA：MIT；armadaos-freedom / tb710fu-hyperos：GPL-2.0）的许可与致谢见 [CREDITS.md](CREDITS.md)。
- 转载/引用请保留致谢与来源。

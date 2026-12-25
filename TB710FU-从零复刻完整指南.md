# TB710FU 双系统从零复刻完整指南（自包含版，单文档交付）

> **一份文档走完全程，不拆分、不引用其他文件。** 复制这一篇 + 资源包即可交给任何智能助手或开发者。
> 起点：**原厂 ZUXOS 1.5.04.519 单系统**、`slot=_a`、`verifiedbootstate=green`、未做任何双系统改动。
> 终点：**A 槽原厂 Android（`/data` 64GiB）+ B 槽 UniXNU UEFI + Windows 11（约 150GiB）**，双向设备内自动切换。
> 版本 v1.0 ｜ 2026-12-24 ｜ 验证设备：Lenovo 小新 Pad Pro GT TB710FU，序列号 `YOUR_DEVICE_SERIAL`（adb `YOUR_ADB_SERIAL`）

---

## 第 0 章 强制约束（最高优先级，逐条遵守）

1. **逐步严格执行**：按第 6 章 Step 0 → Step 9 顺序逐步执行。不得省略、跳过、合并、重排、改写任何关键步骤；不得用"等价实现""更简单的办法"替代已给定的命令、脚本、参数、LBA、GUID、文件路径或固件版本。
2. **不得擅自替换资源**：不得更换、降级、升级或用网络下载物代替包内任何源码、工具、脚本、配置、二进制工具（`timer`/`ksud`/`xbl_s_devprg_ns.melf`）、GPT 表或构件；不得修改包内脚本的硬编码路径、分区表、CRC、签名与哈希。
3. **严禁自行补齐已排除的系统镜像**：第 4.2 节列出的镜像/目录**不在资源包内**，属于使用方必须自备的输入。接收方**不得**从网络下载、从其他机型移植、重新生成、伪造、拼凑或用占位文件代替；也不得在缺少这些文件时"先跑通其余步骤"。
4. **条件不满足必须停止并说明原因**：任一前置条件（第 3 章）、输入文件（第 4.3 节）、校验值或单步验收不满足时，**立即停止**，用文字报告"缺少/不符的具体项、所在步骤、期望值、实测值"，等待使用方处理。不得猜测、不得继续下一步、不得自动尝试修复或回退方案。
5. **解压根目录锁定**：资源包内所有脚本使用 `D:\shuaji` 绝对路径，**必须解压到 `D:\shuaji`**（保持目录结构）。解压到其他路径属于条件不满足，必须停止。
6. **禁止 U-Boot 绕过**：必须使用重编的 **UniXNU UEFI** 引导。禁止使用 U-Boot、fastboot 直接引导或其他第三方引导器替代。
7. **禁止触碰 `super` 分区结构与 `userdata` 数据**：除第 6 章 Step 6 明确指定的 `odm` 3 个 extent 外，不得改写 `super` 任何字节；不得格式化、擦除或调整 `userdata`（64GiB）与 `windows`（约 150GiB）数据区。
8. **9008 操作须获明确授权**：任何 EDL/9008 写操作前必须确认使用方已明确授权且设备处于 9008（`VID_05C6&PID_9008`）；严禁在 **900E**（panic 内存转储模式）下刷写。
9. **失败即停**：任一步失败按第 8 章对应条目处理；凡标注"停止并回报"的场景，不得自行重试第三次或改用其他脚本。

---

## 第 1 章 目标与适用范围

### 1.1 目标
- 在 Lenovo 小新 Pad Pro GT **TB710FU** 上实现 **原厂 Android（A 槽，`/data` 固定 64GiB）+ Windows 11（B 槽，约 150GiB）** 双系统。
- 使用**重编的 UniXNU UEFI** 作为 B 槽引导器，菜单可选 Windows 11 / Android / Fastboot / Recovery / EDL 等。
- 达成**双向设备内自动切换，日常不依赖电脑、adb、9008**：
  - Windows → Android：重启进 UniXNU 菜单 → 选「Android」卡片（固件自动写 Android 态 GPT 表 + 切槽复位）；
  - Android → Windows：桌面长按**音量下 ≥3 秒**（odm 自启服务临时提权 → 调 boot HAL `setActiveBootSlot(1)` → 关 root → 重启 → B 槽固件自动写 Windows 态 GPT 表并引导 Windows）。

### 1.2 适用范围（严格限定）
| 项目 | 已验证值 |
|---|---|
| 机型 | Lenovo 小新 Pad Pro GT TB710FU |
| 芯片 | SM8650（SM8650Q-AB） |
| 设备序列号 | `YOUR_DEVICE_SERIAL`（adb 序列号 `YOUR_ADB_SERIAL`） |
| UFS | 256GiB，4K 扇区，LUN0 61390848 扇区，LUN4 1048576 扇区 |
| Android | ZUXOS 1.5.04.519，内核 `6.1.157-android14-11-g82d681c9b06b-ab14634535` |
| Windows | Windows 11 on ARM64，Mu-Silicium 载荷 `EFI\WOA\mu-p1-win11.bin` |
| 引导器 | 自编 UniXNU UEFI（BootShim + `SILICIUM_UEFI.fd` + DTB，Android v4 boot 载体） |

**不适用**：其他机型、其他序列号、其他 UFS 容量或分区表、其他 Android 大版本。若设备不同，即使同为 TB710FU，也不能直接套用本包的 GPT 表与 LBA——**必须停止并说明原因**。

### 1.3 读完要能回答的三个问题（答不上就别动手）
1. 为什么 **Windows 必须用标准 ESP/Basic Data TypeGUID**，而 **Android 必须用自定义 TypeGUID**？为什么一套 LUN0 分区表满足不了两边？
2. 为什么 Android → Windows 必须靠 **TimerRoot-Next 临时 root + KernelSU** 调 `setActiveBootSlot()`？切完槽为什么要立刻关掉 root？
3. 为什么 Windows 崩溃/强制关机后可能进 **900E 黑屏**？`GuardWindowsSlotState()` 的四层守护怎么防的？

（答案见第 2 章。）

---

## 第 2 章 技术原理（为何不可简化）

### 2.1 双 GPT 视图（最核心）
- 高通 **XBL/TZ PAS** 在 Android 启动路径上校验分区表：`w_esp` 用标准 ESP GUID、`windows` 用与 `modem_a` 相同的 Basic Data GUID → 触发 PAS 鉴权失败 → kernel SPSS panic（症状：开机进 **900E 黑屏**）。
- **Windows 又必须** `w_esp`=标准 ESP `c12a7328-f81f-11d2-ba4b-00a0c93ec93b`、`windows`=Basic Data `ebd0a0a2-b9e5-4433-87c0-68b6b72699c7` 才能挂载分区。
- **结论**：单套 LUN0 表无解，必须「双 GPT 视图 + 切系统时写对应表」：
  - Android 态：`l0_ent_a_custom.bin`（`w_esp`=`1e4b5f2a-9c3d-4e71-8b62-7a0d3c5e9f11`，`windows`=`9a7c2e44-6f18-4b3d-92a5-5d8e1c0b7f22`）+ `l4_stock_ent.bin` + `bBootLunEn=1`；
  - Windows 态：`l0_ent_b.bin`（标准 GUID）+ `l4_ent_b2.bin` + `bBootLunEn=2`；
  - 两套表**已内嵌固件** `Tb710fuGptTables.h`，由 `DoSlotSwitch()`（+`SetSlotA`/`DoResetSlot`）与 `DoBootWin11()` 在设备内自动写，四套 entries+header 的 CRC 预校验。

### 2.2 临时 root 切槽（Android → Windows）
未 root 的 Android 调不动 `setActiveBootSlot()`（写 LUN4 槽属性 + `bBootLunEn`）。所以用 mac 同款：
`odm` 下建 `autoslot.rc` 自启服务 + `autoslot.sh` 监听音量下长按 → `timer --conf timer.conf fake`（CVE-2026-98260 临时 fake root）→ `ksud late-load --kmi android14-6.1 --allow-shell` → `su` → `service call android.hardware.boot.IBootControl/default 1` 查当前槽 → `service call .../default 9 i32 1`（setActiveBootSlot(1)）→ `pkill -9 -x timer` + `ksud feature set su_compat 0` 关 root → `reboot`。
**不刷 `boot_a`/`init_boot_a`/系统分区**；**严禁 `rmmod kernelsu` 或 `ksud unload`**（会 panic）。

### 2.3 Windows 启动守护（防 900E 复发）
- 根因链：Android HAL `setActiveBootSlot(1)` 只写 `boot_b=0x3F`（active + tries=7，**没有 successful 位**）。Windows 驱动崩溃/强制关机后，XBL 判定 B 槽未成功启动 → 回退 LUN4 到 A 槽；此时 LUN0 又是 Windows 标准 GUID → 正是触发 PAS 的组合 → 900E 黑屏。
- 守护：`DoBootWin11()` 开头调用 `GuardWindowsSlotState()`，每次引导 Windows 前对齐四层：
  1. **LUN4 槽属性**（`boot_b=0x7f` active+successful+tries=7、`boot_a=0x7a` inactive+successful；LUN4 Windows 表也内嵌在 `Tb710fuGptTables.h`）；
  2. `bBootLunEn = 2`；
  3. LUN0 标准 GUID 表；
  4. 清空 `misc` BCB。
- LUN4 一致时不写盘（避免磨损），任一步失败即中止引导。目标：`boot_b` 的 successful 位始终为 1，XBL 不会回退 A 槽。

### 2.4 信任链（AVB）
- `abl_a`/`abl_b` 用 **CN279**（只信任 AOSP testkey `2597c218…`）。`vbmeta` 必须是**完整 23 描述符**（`vbmeta_a_testkey.img` / `vbmeta_b_full_unixnu_v2.img` / `vbmeta_system_b_testkey.img`），**精简版会红字/回 fastboot**。
- `boot_b` 载体必须满足 UEFI 判定：Android v4 boot 头 `kernel_size < 4MiB`、`ramdisk_size=0`，且 AVB `rollback_index_location=3`。
- `abl_a` 在 LUN4 条目顺序早于 `abl_b`，且 PartitionDxe 不筛 `QCOM_INACTIVE`，所以实际运行的总是 `abl_a` —— 因此 `dualboot` 始终把 CN279 放 `abl_a`。

---

## 第 3 章 前置条件（缺任一项即停止）

### 3.1 主机环境（Windows x64）
Windows 10/11 x64；已安装 Git for Windows（Git Bash）、7-Zip、Python 3（可被 `python` 调用）、PowerShell 5.1+；已安装高通 9008（Qualcomm HS-USB QDLoader 9008）驱动与 ADB 驱动；磁盘剩余空间 ≥ 25GB；设备 USB 直连（不用无数据线/扩展坞）。

### 3.2 使用方授权与设备状态
- 使用方已**明确授权**对序列号 `YOUR_DEVICE_SERIAL` 这台设备执行 9008 刷写（会改写分区表与引导分区，存在变砖风险）。
- 设备电量 ≥ 50%，可稳定进入 9008：冷关机（长按电源 15–20 秒）→ 按住**音量+**插 USB → 设备管理器出现 `VID_05C6&PID_9008`。
- 使用方已自行备份设备全部重要数据（`/data` 会被保留但存在操作风险）。

### 3.3 必须已就位的自备系统镜像（详见 4.3）
- 原厂固件包/备份（含 `boot_a.bin`、`vbmeta_system_a.bin`、`boot_a_resign.img`、`abl_a_cn279.img` 等）；
- Windows 11 ARM64 镜像与驱动（含 `mu-p1-win11.bin` 及 `w_esp`、`windows` 分区内容）；
- 若目标设备已有可用 Windows 11 分区内容，则无需重新制作，但必须由使用方明确确认。

---

## 第 4 章 输入、输出与文件清单

### 4.1 输入与输出
**输入**：资源包 `TB710FU-dualboot-repro-bundle.7z` + 本文档 + `TB710FU-dualboot-bundle-manifest.txt`；4.3 节自备镜像/备份（由使用方放置）。
**输出**：① A 槽原厂 Android（`/data` 64GiB，`w_esp`/`windows` 自定义 GUID，带 `autoslot` 自启服务）；② B 槽 UniXNU UEFI + Windows 11（`w_esp`/`windows` 标准 GUID，约 150GiB）；③ Step 7/8/9 验收证据（adb 输出、COM6 枚举、Windows 桌面确认、切换耗时）。

### 4.2 资源包纳入清单（解压后位于 `D:\shuaji\`）
| 路径 | 内容 | 用途 |
|---|---|---|
| `work_dl\edl_session.py`、`edl_config.json`、`edl_cli.py`、`fix_b_trust.py` | EDL/Firehose 会话（含横幅竞争修复、分块 SHA256 校验）、GPT 读取 | 全部 9008 读写基础 |
| `work_dl\build_unixnu_win.sh`、`build_unixnu_boot_gz.py`、`build_unixnu_boot.py`、`build_images.py`、`build_esp.py`、`build_slot_sw.py`、`build_android_community.py`、`build_vbmeta_b_min.py`、`build_layout.py`、`fv_tool.py`、`pe_gen.py` | 固件编译、boot 载体打包、镜像/布局/vbmeta 生成 | Step 1–3 |
| `work_dl\flash_new_fw_b.py`、`flash_macstyle_layout.py`、`flash_dualboot.py`、`flash_android_community.py`、`dualboot_switch.py`、`deploy_in_device_switch.py`、`finish_in_device_setup.py`、`test_mixed_guid.py`、`restore_android_a_v2.py`、`restore_std_guid_b.py`、`pc_switch_to_menu_edl.py` | 9008 刷写、双 GPT 视图切换、autoslot 部署、恢复脚本 | Step 4–6、失败处理 |
| `work_dl\build\l0_*.bin`、`l4_*.bin`、`layout_manifest.json`、`build_hashes.json`、`unixnu_bootshim.bin` | 两套经验证的 LUN0/LUN4 GPT 表、布局清单、BootShim | 分区表写入与布局校验（配置，非系统镜像） |
| `work_dl\platform-tools\` | ADB/Fastboot | 验收与部署 |
| `work_dl\pylib\`（capstone/keystone/unicorn） | Python 反汇编/模拟依赖 | 脚本依赖 |
| `work_dl\temp_root\`（`timer`、`ksud`、`timer.conf`、`*.sh`、两枚 APK） | TimerRoot-Next + KernelSU 临时 root 与 `autoslot.sh`/`to_win*.sh` | Step 6 |
| `work_dl\dualboot-artifacts\`（`artifacts\`+`scripts\`+README） | `odm_autoslot_data.img`、`init_boot_debug.img`、`vbmeta_autoslot.img` | Step 6（配置载荷，非系统镜像） |
| `work_dl\lun0_head40.bin`、`lun0_last2.bin`、`lun4_head40.bin`、`lun4_last40.bin`、`lun4_back40.bin` | 原厂 GPT 头/尾转储（≤160KB） | 布局重建参考 |
| `_repos\unixnu_uefi_src_new\` | UniXNU UEFI 平台源码（含 `tb710fuPkg` 全部修改：`Tb710fuGptTables.h`、`Tb710fuMenu.c`、`Tb710fuJump.S`、`Tb710fuUfsDxe.c`） | Step 1 |
| `_repos\Mu-Silicium\`（排除 `Build\` 与 `.git`） | EDK2/Mu 构建树 | Step 1 |
| `_repos\llvm-mingw-20261215-ucrt-x86_64\` | CLANGPDB 工具链 | Step 1 |
| `_repos\unixnu_core\`、`_repos\DarwinBoot\`、`_repos\TB710FU-WOA-unlockfree\`、`_repos\tb710fu-dualboot\`、`_repos\dualboot_src\`、`_repos\unlockfree\` | UniXNU 核心包、BootShim/avbtool/testkey、参考方案 | Step 1–3、参考 |
| `_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\`（仅 `runtime\`、`firmware\`、`tools\`、`extras\`、`kit\`、`docs\`，排除 `work\`） | EDL 客户端、`xbl_s_devprg_ns.melf` loader、Python 运行时 | Step 4–6 |
| `TB710FU-FROM-ZERO.md`、`TB710FU-DUALBOOT-TASK.md`、`TB710FU-DUALBOOT-DESIGN.md`、`README-*.md` | 同内容的其他文档（本文已自包含，这些仅作额外参考） | 参考 |

### 4.3 明确排除范围（不在资源包内，严禁助手自行补齐）
| 排除项 | 体积 | 性质与原因 |
|---|---|---|
| `_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\` | 51 GiB | 原厂分区备份、woa-stage、Windows 镜像，体积过大且含设备专属数据 |
| `_repos\Mu-Silicium\Build\` | 126 MiB | 可重建编译输出，由 Step 1 生成 |
| `work_dl\build\w_esp.raw` | 285 MiB | ESP 分区镜像，须由使用方自备 Windows 镜像构建 |
| `work_dl\build\unixnu_boot_gz.img`、`unixnu_boot_b.img`、`unixnu_boot_a_t0.img`、`boot_b_uboot.img`、`boot_a_android_testkey.img` | 各 100 MiB | 分区刷机引导镜像，由 Step 2 重建 |
| `work_dl\build\mu_p1_win11_extracted.bin` | 4 MiB | 从使用方 Windows 镜像提取的 Mu 载荷 |
| `work_dl\build\abl_b_cn279.img`、`vbmeta_*.img`、`vendor_boot_b_dtb.bin`、`slot_sw.bin` | 64 KiB–1 MiB | 从使用方原厂/Windows 镜像提取或签名 |
| `work_dl\unixnu\SILICIUM_UEFI*.fd`、`_repos\unixnu_uefi_src_new\Artifacts\SILICIUM_UEFI.fd` | 各 3 MiB | 预编译固件 FD，由 Step 1 重建，禁止直接使用 |
| `work_dl\live_*.bin`、`pstoredump_*.bin`、`*_dump*`、实验脚本与日志 | 数百 MiB | 临时转储与一次性实验文件 |
| Windows 11 ARM64 安装镜像、驱动包、原厂完整固件包 | 数 GiB–数十 GiB | 使用方自备，见 4.4 |

> **上述排除项一律不得由接收方自行下载、生成、伪造或从其他设备/机型拷贝补齐。**

### 4.4 使用方必须自行准备（助手仅核对，不补齐）
使用方须将以下文件放到 `D:\shuaji\` 对应路径并告知助手；助手逐一核对存在性和 SHA256（若使用方无法提供哈希，记录实测值并**停止等待使用方确认**，不得假定其正确）：

| 路径（相对 `D:\shuaji`） | 用途 | 对应脚本 |
|---|---|---|
| `_tools\flashkit\...\work\backup\YOUR_DEVICE_SERIAL-20261217-144319\boot_a.bin` | A 槽原厂 boot | `flash_macstyle_layout.py` |
| 同上目录 `\vbmeta_system_a.bin` | A 槽原厂 vbmeta_system | `flash_macstyle_layout.py` |
| `_tools\flashkit\...\work\woa-stage\boot_a_resign.img` | boot 载体基底（含 AVB 头/回滚索引/属性） | `build_unixnu_boot_gz.py` |
| `_tools\flashkit\...\work\woa-stage\abl_a_cn279.img` | CN279 ABL（信任 AOSP testkey） | `flash_macstyle_layout.py`、`deploy_in_device_switch.py` |
| `work_dl\build\vendor_boot_b_dtb.bin` | 从原厂 `vendor_boot_b` 提取的 DTB | `build_unixnu_boot_gz.py` |
| `work_dl\build\vbmeta_a_testkey.img`、`vbmeta_b_full_unixnu_v2.img`、`vbmeta_system_b_testkey.img` | 完整 23 描述符 testkey 链 vbmeta（**精简版会红屏/回 fastboot**） | `flash_macstyle_layout.py`、`build_android_community.py` |
| `work_dl\build\w_esp.raw`（285MiB）与 `windows` 分区内容、`\EFI\WOA\mu-p1-win11.bin` | Windows 11 ARM64 引导与系统 | Windows 启动 |
| `work_dl\build\unixnu_boot_gz.img`（100663296B） | Step 2 产物；若跳过 Step 1–2 则须由使用方提供已验证镜像（含 Windows 启动守护版本，sha256 前 16 位 `b2c769d11c822f9f`） | `flash_new_fw_b.py`、`flash_macstyle_layout.py` |

> 若设备已有可用 Windows 11 且 `w_esp`/`windows` 内容完好，该部分可由使用方书面确认视为"已就位"；**但任何镜像缺失仍不得由助手补齐**。

---

## 第 5 章 路线图与「验证密码」

### 5.1 从原厂单系统出发的阶段骨架
- **阶段 0 确认起点**：用 `adb` 确认 TB710FU、ZUXOS 1.5.04.519、`ro.boot.slot_suffix=_a`、`sys.boot_completed=1`、`verifiedbootstate=green`。若不是 → 先用 9008 原厂备份恢复回单系统再开始。
- **阶段 1 准备与校验（Step 0）**：解压到 `D:\shuaji\` → `7z t` → 核对 manifest 与自备文件 → 冷关机进 9008。
- **阶段 2 从源码重建引导器（Step 1–3）**：编译 UniXNU UEFI → 打 boot 载体 → 核对 GPT 表与布局。
- **阶段 3 刷入双系统（Step 4–5）**：建 A=Android / B=UniXNU+Windows 布局 → 收尾 Windows 态双 GPT → 刷入含守护的新固件。
- **阶段 4 部署 Android 侧自动切换（Step 6）**：写 `abl_a`/`init_boot_a`/`odm`/`vbmeta_a` → push 临时 root 构件 → 起 `autoslot`。
- **阶段 5 验收闭环（Step 7–9）**：Windows→Android → Android→Windows → 再跑一轮。

### 5.2 验证密码（每一步怎么知道你做对了）
| 节点 | 必须看到 |
|---|---|
| 原厂起点 | `ro.boot.slot_suffix=_a`、`ZUXOS 1.5.04.519`、`verifiedbootstate=green` |
| Step 1 编译 | 退出码 0；`SILICIUM_UEFI.fd` = 3145728B；`Tb710fuMenu.efi` 含双 GPT 表与 `guard LUN4` 字符串 |
| Step 2 载体 | `unixnu_boot_gz.img` = 100663296B；`built & verified`；AVB 验签 OK |
| Step 3 表 | LBA/GUID 与附录 B 完全一致；`super` 不动 |
| Step 4–5 引导 | COM6 `VID_1209&PID_0001\TB710FUUEFI001` 出现 → 10s 自动离开 → Windows 桌面；C 盘约 150GB |
| Step 6 Android | adb 就绪、`_a`、`/data` 64G、`w_esp`/`windows` 自定义 GUID、`init.svc.autoslot=running`、9 路 `getevent` |
| Step 7 回安卓 | 15–20s 进 Android，全程无 9008/电脑/adb |
| Step 8 进 Windows | 长按≥3s → adb 断开 → COM6 → 10s → Windows 桌面，无 9008/900E |
| 串口守护日志 | `win11: guard LUN4 already B (successful)` / `guard LUN0 GPT -> standard (Windows)` / `guard BCB cleared` |

> 串口读法：`COM6`，115200bps；只读命令 `help`、`diag`、`slot`。**不要**在菜单里乱发写操作命令。

---

## 第 6 章 执行顺序（逐步执行，每步先核前置、后核验收）

### Step 0 — 环境核对与资源包解包
- **前置**：第 3 章全部满足；使用方已提供 4.4 文件清单及授权。
- **操作**：
  1. 将 `TB710FU-dualboot-repro-bundle.7z` 解压到 `D:\shuaji\`（覆盖同名文件，保留目录结构）。
  2. `7z t TB710FU-dualboot-repro-bundle.7z` 校验完整性。
  3. 核对 `D:\shuaji\work_dl\edl_session.py` 等清单条目存在；核对 4.4 自备文件逐一存在。
  4. 冷关机进 9008，执行 `Get-PnpDevice -PresentOnly | ? { $_.InstanceId -match 'VID_05C6&PID_9008' }` 确认 9008 就绪；若出现 `VID_05C6&PID_900E` 则为 panic 转储模式，**停止**，请用户冷关机→按住音量+重进 9008。
- **验收**：7z 无错误；清单与自备文件齐全；9008 枚举为 `VID_05C6&PID_9008`。
- **失败处理**：任一不符 → 停止并回报具体缺失项。

### Step 1 — 编译 UniXNU UEFI 固件
- **前置**：Step 0 通过；`_repos\llvm-mingw-...`、`_repos\Mu-Silicium`、`_repos\unixnu_uefi_src_new` 完整。
- **操作**：
  ```bash
  cd /d/shuaji/work_dl && bash build_unixnu_win.sh
  ```
  脚本使用 `CLANGPDB/AARCH64`，`-D TB710FU_ENABLE_UFS=0 -D FD_BASE=0xA7100000 -D FD_SIZE=0x300000`，产物位于 `_repos\Mu-Silicium\Build\tb710fuPkg\DEBUG_CLANGPDB\FV\SILICIUM_UEFI.fd`，将其复制为 `D:\shuaji\work_dl\unixnu\SILICIUM_UEFI.fd`。
- **验收**：退出码 0；`SILICIUM_UEFI.fd` 大小 **3145728 字节（0x300000）**；`Tb710fuMenu.efi` 包含内嵌 `Tb710fuGptTables.h` 两套 GPT 表与守护代码。
- **失败处理**：编译失败 → 停止并回报完整错误日志末 50 行；不得改用预编译 FD 或 U-Boot。

### Step 2 — 生成 B 槽 boot 引导载体
- **前置**：Step 1 通过；4.4 中 `boot_a_resign.img`、`vendor_boot_b_dtb.bin` 已就位。
- **操作**：
  ```bash
  python D:\shuaji\work_dl\build_unixnu_boot_gz.py
  ```
  该脚本将 `unixnu_bootshim.bin`(192B) + `SILICIUM_UEFI.fd`(3MiB) gzip 压缩后追加 DTB，套用 `boot_a_resign.img` 的 AVB 头、salt、属性与回滚索引，以 `testkey_rsa4096.pem` 签名输出 `D:\shuaji\work_dl\build\unixnu_boot_gz.img`。
- **验收**：输出文件恰好 **100663296 字节**；脚本内部 `gzip roundtrip + appended dtb verified`、`built & verified` 全部通过；AVB hash 与签名校验通过。
- **失败处理**：断言失败或大小不符 → 停止并回报；不得跳过 AVB 签名或用未签名镜像替代。

### Step 3 — 核对两套 GPT 表与分区布局
- **前置**：Step 2 通过。
- **操作**：核对 `work_dl\build` 中核心表文件存在且哈希匹配附录 A；核对 `layout_manifest.json` 中 LBA（见附录 B）；如需从原厂头重建可运行 `python D:\shuaji\work_dl\build_layout.py`（仅在原厂头转储与当前设备一致时）。
- **验收**：`userdata` LBA `5105064..21882279`（64GiB）、`w_esp` `21882280..21951911`、`windows` `21951912..61390842`（150.45GiB）；`w_esp`/`windows` 在 Android 态为自定义 GUID、在 Windows 态为标准 GUID；`super` 不被改动。
- **失败处理**：任一 LBA/GUID/哈希不符 → 停止并回报；不得手工修改表或 CRC。

### Step 4 — 9008 刷入基础双系统与 Windows 态 GPT
- **前置**：Step 3 通过；设备处于 9008；4.4 中 `abl_a_cn279.img`、`boot_a.bin`、`vbmeta_system_a.bin`、完整 vbmeta 链、`w_esp.raw`/Windows 分区内容均由使用方确认就位。
- **操作**：
  1. 若设备尚未写入 Windows 分区内容，由使用方按其自备 Windows 11 ARM64 镜像与驱动完成 `w_esp`/`windows` 部署（**助手不得代劳生成镜像**）。
  2. 执行 `python D:\shuaji\work_dl\flash_macstyle_layout.py` 建立 A=Android / B=UniXNU+Windows 的引导与槽位状态；随后执行 `python D:\shuaji\work_dl\dualboot_switch.py windows` 写最终 Windows 态双 GPT（`l4_ent_b2.bin` + `l0_ent_b.bin` + `misc` 清零 + `bBootLunEn=2`）并复位。
  3. 复位后 PC 应出现 `USB\VID_1209&PID_0001\TB710FUUEFI001`（COM6，UniXNU UEFI 串口），10 秒默认倒计时后自动进入 Windows 11。
- **验收**：Windows 11 进桌面、C 盘约 150GB；未出现蓝色转圈超 5 分钟、未退回 UEFI 菜单、未进 9008。
- **失败处理**：Windows 转圈/退回菜单 → 停止并回报（常见原因是 `w_esp`/`windows` 未用标准 GUID 或 Windows 镜像不可用）；不得用自定义 GUID 强刷。

### Step 5 — 刷入含设备内切表逻辑与守护的新 UniXNU 固件
- **前置**：Step 4 通过；用户再次确认允许 9008 写 `boot_b`。
- **操作**：用户手动将设备切到 9008 → 执行：
  ```bash
  python D:\shuaji\work_dl\flash_new_fw_b.py
  ```
  脚本读 LUN0/LUN4 GPT 定位 `boot_b`，写入并逐字节/设备摘要校验 `build\unixnu_boot_gz.img`，随后写 Windows 态 LUN4/LUN0 表、清 `misc` 1MiB、设 `set_boot_lun(2)`、冷复位。
- **验收**：日志出现 `[VERIFY OK]` 与 `RESET into B slot (new UniXNU firmware)`；复位后 COM6 出现、约 10 秒自动进 Windows 桌面。
- **失败处理**：digest NAK / 校验失败 / 无限超时 → 停止并回报（不要重复盲刷，先确认是否 900E 或驱动异常）。

### Step 6 — 部署 A 槽 autoslot 自启与临时 root
- **前置**：Step 5 通过；4.4 中 `abl_a_cn279.img` 已就位；`dualboot-artifacts\artifacts\` 三个配置载荷哈希匹配附录 A。
- **操作**：
  1. 用户手动将设备切到 9008。
  2. 执行 `python D:\shuaji\work_dl\finish_in_device_setup.py`。脚本按序写入：`abl_a`(CN279) → `init_boot_a`(debug) → `odm` 3 extents（`super` 内 512B td 偏移：`(3032,2048)`、`(48,29616304)`、`(16,34380960)`）→ **`vbmeta_a`(autoslot，必须最后写)** → Android 态 LUN4/LUN0 GPT + `misc` 清零 + `bBootLunEn=1` → 复位；随后等 adb、push `timer`/`ksud`/`timer.conf`/`*.sh` 到 `/data/local/tmp/` 并 `setprop ctl.start autoslot`。
  3. **设备标识适配（唯一允许的改动）**：`finish_in_device_setup.py` 第 32 行与 `dualboot_switch.py` 第 66 行含原设备 adb 序列号 `YOUR_ADB_SERIAL`。仅当使用方明确确认当前设备为同序列号 `YOUR_DEVICE_SERIAL` 时保持原样；否则**停止并回报**，不得擅自替换。
- **验收**：adb 就绪；`getprop ro.boot.slot_suffix` = `_a`；`/data` 64G；`w_esp`/`windows` 为自定义 GUID；`getprop init.svc.autoslot` = `running`；9 路 `getevent` 监听进程正常。
- **失败处理**：vbmeta 写入顺序错、红字、Android 进不去或 `/data` 不是 64G → 停止并回报；**不得** rmmod kernelsu 或 `ksud unload`（会 panic）。

### Step 7 — 验收 Windows → Android（设备内自动）
- **前置**：当前在 Windows 桌面。
- **操作**：Windows 内重启 → 进 UniXNU 中文菜单 → 按一下音量下停止 10 秒倒计时并选中「Android」卡片 → 按电源键确认（或触屏直接点「Android」）。
- **验收**：固件自动写 Android 态 LUN0 表 + 切 A 槽 + 清 BCB 复位；约 15–20 秒后 Android 桌面就绪，`adb devices` 显示 `device`，`ro.boot.slot_suffix=_a`，`/data` 64G。全程**未进 9008、未连串口、未用 adb 触发**。
- **失败处理**：回 Windows / 红字 / 卡菜单 → 停止并回报屏幕与 COM6 输出。

### Step 8 — 验收 Android → Windows（设备内自动，无电脑/无 adb）
- **前置**：Step 7 通过，Android 桌面已解锁；**拔掉或忽略 USB，不执行任何 adb 命令**。
- **操作**：在 Android 桌面**真实长按音量下 ≥3 秒**。
- **验收**：adb 连接断开 → PC 出现 `USB\VID_1209&PID_0001\TB710FUUEFI001`（COM6，B 槽 UniXNU）→ 10 秒默认倒计时自动写 Windows 标准 GUID 表并加载 `EFI\WOA\mu-p1-win11.bin` → 串口消失 → 平板进入 **Windows 11 桌面**。
- **失败处理**：未触发 → 只读检查 `getprop init.svc.autoslot` 与 `autoslot.sh` 按键监听，不重刷；若进 9008 或红字 → 停止并回报。

### Step 9 — 完整闭环复验
- 重复 Step 7 → Step 8 一遍，确认 `Windows → Android → Windows` 连续两次稳定，且全程不依赖电脑、adb、9008。
- 输出验收记录：两端系统版本、分区容量、切换耗时、是否出现 9008/红字/转圈。

---

## 第 7 章 验收标准（总表）

| # | 检查项 | 通过标准 |
|---|---|---|
| A1 | 资源包完整性 | `7z t` 无错误，manifest 条目齐全 |
| A2 | 固件 | `SILICIUM_UEFI.fd` = 3145728B，`Tb710fuMenu.efi` 含双 GPT 内嵌表与守护 |
| A3 | boot 载体 | `unixnu_boot_gz.img` = 100663296B，AVB hash/签名通过 |
| A4 | Android 槽位与容量 | `_a`，ZUXOS 519，`/data` = 64GiB，`w_esp`/`windows` 自定义 GUID |
| A5 | Windows 槽位与容量 | B 槽 UniXNU → Windows 11 桌面，C 盘约 150GiB，`w_esp`/`windows` 标准 GUID |
| A6 | 引导链 | COM6 `VID_1209&PID_0001\TB710FUUEFI001` 出现并在默认倒计时后自动离开 |
| A7 | Windows→Android | 菜单选 Android 后 15–20s 进 Android，无 9008/电脑/adb |
| A8 | Android→Windows | 长按音量下 ≥3s 后自动进 Windows 桌面，无 9008/电脑/adb |
| A9 | root 清理 | 切槽前 `timer` 已被 kill、`su_compat=0`；Android 侧无常驻 root |
| A10 | 数据保护 | `super`（除指定 odm 3 extents）与 `userdata` 数据区未被改写 |

---

## 第 8 章 失败处理与禁止事项

### 8.1 失败处理（按场景"停止并回报"，不自行猜测修复）
| 现象 | 判断 | 处理 |
|---|---|---|
| 设备管理器显示 `VID_05C6&PID_900E` | 内核 panic 内存转储，非 9008 | **停止**；请用户冷关机→按住音量+重进 9008 |
| 9008 不识别 / 驱动异常 | 主机侧问题 | **停止**；请用户安装/重装高通 9008 驱动后重进 |
| Firehose digest NAK / 无限超时 | 横幅竞争或 USB 不稳 | **停止**；确认用 `edl_session.py` 的 `install_banner_fix()`，换 USB 口/线后由用户确认重试 |
| 红字（验证失败）/ 无限重启回 fastboot | vbmeta 链不完整或 ABL 不匹配 | **停止**；核对是否用完整 23 描述符 testkey vbmeta 与 CN279 ABL，回报日志 |
| Android 进不去或 `/data` 不是 64G | GPT 表或槽位不符 | **停止**；回报 `read_gpt` 输出，不得手改表 |
| Windows 蓝色转圈 >5 分钟或退回菜单 | `w_esp`/`windows` GUID 非标准或系统镜像问题 | **停止**；回报 Windows 态 LUN0 TypeGUID 与镜像来源，不得用自定义 GUID 强刷 |
| autoslot 未触发（长按无反应） | 服务未起或按键监听异常 | **停止**；只读检查 `init.svc.autoslot` / `getevent`，不得重刷 boot_a |
| 长按后直接 9008 / 黑屏不恢复 | 异常复位 | **停止**；回报最后屏幕画面与 COM6 输出 |
| 任一 4.4 文件缺失或哈希不符 | 输入不满足 | **停止并说明原因**；严禁自行补齐系统镜像 |

### 8.2 失败与回退原则
- 任何异常先**停止并回报**（屏幕停在哪个画面 + 串口/COM6 输出 + 9008/900E/adb 枚举状态）。
- 900E → 冷关机→音量+进 9008，让用户确认；期间**不要开机反复尝试**（会累计失败次数）。
- 恢复原厂单系统：用 9008 原厂备份恢复（flashkit `tb710fu.py restore` 或 `README-RESTORE.md`），再重新从阶段 0 开始。
- **禁止**：猜着修、用未验证的替代脚本、绕过 AVB、换回 U-Boot。

### 8.3 禁止事项
1. 禁止省略、跳过、改写、合并第 6 章任何关键步骤或命令。
2. 禁止替换包内任何源码、脚本、工具、配置、GPT 表、`timer`/`ksud`/loader。
3. 禁止自行补齐、下载、生成、伪造第 4.3 节排除的任何系统镜像或目录。
4. 禁止在条件不满足时继续执行或"先做能做的部分"。
5. 禁止使用 U-Boot / fastboot 直接引导替代 UniXNU UEFI。
6. 禁止修改 `super` 分区结构（除 Step 6 指定 odm 3 extents）、禁止擦除/格式化 `userdata` 与 `windows`。
7. 禁止在 900E 下刷写；禁止未获用户明确授权时进入 9008 写操作。
8. 禁止刷 `boot_a`/`init_boot_a`/系统分区来"补 root"；禁止 `rmmod kernelsu` 或 `ksud unload`。
9. 禁止使用精简版 vbmeta（会红屏/回 fastboot）；禁止把 Android 自定义 GUID 写进 Windows 态 GPT，或把标准 GUID 写进 Android 态 GPT。
10. 禁止把本包 GPT 表/LBA 套用到其他设备或序列号。

---

## 第 9 章 容易踩的坑（本机实测过的）

| 坑 | 症状 | 正确做法 |
|---|---|---|
| 精简 vbmeta | 红字 / 回 fastboot / `slot-unbootable` | 用完整 23 描述符 testkey vbmeta（三个文件） |
| LUN0 用标准 GUID 给 Android | 900E 黑屏（SPSS PAS panic） | Android 态必须自定义 GUID（`l0_ent_a_custom.bin`） |
| LUN0 用自定义 GUID 给 Windows | 转圈 >5 分钟退回菜单 | Windows 态必须标准 GUID（`l0_ent_b.bin`） |
| Windows 崩溃后回退 A 槽 | 900E | 新固件 `GuardWindowsSlotState()` 把 `boot_b` successful 位钉住；**旧固件没有这个守护** |
| 在 900E 下刷写 | 设备无响应/变砖 | 900E ≠ 9008，**严禁刷**；冷关机→音量+重进 9008 |
| Firehose digest NAK / 无限超时 | 横幅竞争/USB 不稳 | 用 `edl_session.py` 的 `install_banner_fix()`；换口换线后由用户确认重试 |
| 换设备/序列号还套 GPT | 启动异常甚至变砖 | 停；GPT 表与 LBA 仅适用 `YOUR_DEVICE_SERIAL` |
| `rmmod kernelsu` / `ksud unload` | panic | 只能 `pkill timer` + `ksud feature set su_compat 0` |
| `getevent` 多设备 | toybox 不支持 | `autoslot.sh` 已改为逐设备后台监听 |

---

## 第 10 章 交付前自检

1. 你现在停在哪一步？该步验收项全部通过吗？证据（命令输出）贴出来。
2. 有没有任何一步用了包外资源或"自己补"的镜像？应该没有。
3. 是否理解并写清了「双 GPT 视图 / 临时 root / 守护」的原因？
4. 设备当前槽位、`bBootLunEn`、LUN0 TypeGUID、`misc` BCB 四层状态与目标态一致吗？

---

## 附录 A — 关键构件 SHA256（用于执行前核对）
| 文件 | SHA256 |
|---|---|
| `work_dl\build\unixnu_bootshim.bin` | `962e477e21602c7c195b5cd8e130b3921368e1adb155ca57dd6e94433eb94a33` |
| `work_dl\build\l0_ent_a_custom.bin` | `fdb467ada079ab936353511d3347cc367abe1dbbcbb0facdf9ecb30a8bc7af2b` |
| `work_dl\build\l0_ent_b.bin` | `b65ad500bd0c4925aac4b2a9e29fc8b89b77b9023e8baad8c9f6107d905c6e05` |
| `work_dl\build\l4_stock_ent.bin` | `d98a2f8595fb07cf49d4f1ad846dc52ce8f94bc1bd7be8bb0302fca75123a8de` |
| `work_dl\build\l4_ent_b2.bin` | `0cc17f303eb9ea78970acba9996e99ef9533a2c424f92943aada51facf22d769` |
| `work_dl\temp_root\timer` | `b2bd05d5eac6165007fa4777d6d6beb50175cf424c1b45a83aafc224125dcc95` |
| `work_dl\temp_root\ksud` | `08f891d2a58e530458d9ee0554734a351449a9b9b5929fe30287fc728b133bc4` |
| `work_dl\temp_root\timer.conf` | `9f5da8c821fc263734331cbc457140bb189d904f12a79b511061d5aceb269179` |
| `work_dl\dualboot-artifacts\artifacts\odm_autoslot_data.img` | `6ef435257c4e735c51bb0524ca8b6f450ebf1fb1baacd9faeec175a9944984bb` |
| `work_dl\dualboot-artifacts\artifacts\init_boot_debug.img` | `a5c3b9ba929dce09ef62257cb24d8d859d6c241da1d9df9fdc85e13608bcebb5` |
| `work_dl\dualboot-artifacts\artifacts\vbmeta_autoslot.img` | `d4c13e583c46a882b4a02d03dfe7e00078e832facb33dd5287fb5aaf04efbbb0` |

参考：`work_dl\build\build_hashes.json`（原设备构建产物哈希）。

## 附录 B — 关键常量速查
- **LUN0（4K 扇区，共 61390848）**：主表 LBA 1/2，备份表 LBA 61390847/61390843；`misc` LBA 9096（256 扇区）；`userdata` `5105064..21882279`（64GiB）；`w_esp` `21882280..21951911`（272MiB）；`windows` `21951912..61390842`（150.45GiB）。
- **LUN4**：主表 LBA 1/2，备份表 LBA 1048575/1048571；`nent=96`（LUN0 `nent=32`）。
- **TypeGUID**：Android 态 `w_esp=1e4b5f2a-9c3d-4e71-8b62-7a0d3c5e9f11`、`windows=9a7c2e44-6f18-4b3d-92a5-5d8e1c0b7f22`；Windows 态 `w_esp=c12a7328-f81f-11d2-ba4b-00a0c93ec93b`、`windows=ebd0a0a2-b9e5-4433-87c0-68b6b72699c7`。
- **UFS boot LUN**：Android=1，Windows=2。
- **菜单默认超时**：10 秒；按一下音量上/下即取消倒计时并移动焦点；电源键确认或触屏点卡片。
- **串口**：COM6 `USB\VID_1209&PID_0001\TB710FUUEFI001`，115200bps；只读命令 `help` / `diag` / `slot`。
- **镜像参考哈希**：`unixnu_boot_gz.img` sha256 前 16 位 `b2c769d11c822f9f`（含守护）；`w_esp.raw` `7a5a04ec0ea4694a`；`vbmeta_a_testkey.img` `d8363d311f3500fa`；`vbmeta_b_full_unixnu_v2.img` `7cc9592e5a0885b3`。

## 附录 C — 日常使用与应急（交付给最终用户）
- **Windows → Android**：Windows 重启 → UniXNU 菜单选「Android」。
- **Android → Windows**：Android 桌面长按**音量下 ≥3 秒**。
- **应急 9008**：冷关机（长按电源 15–20 秒）→ 按住音量+插 USB；**勿在 900E 下刷机**。
- **应急切回 Windows**（若 Android 侧异常）：9008 下 `dualboot_switch.py windows`。

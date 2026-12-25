# TB710FU 双系统从零复刻完整指南（自备下载版 · 自包含单文档）

> **本版不随附资源包。** 所有工具、源码、脚本、配置、二进制构件、系统镜像均由使用方/执行方**自行从公开渠道下载或从原厂备份提取**（下载清单见第 4 章）。
> 一份文档走完全程，不拆分、不引用其他文件；起点是**原厂 ZUXOS 1.5.04.519 单系统**（`slot=_a`、`verifiedbootstate=green`、未做任何双系统改动）。
> 终点：**A 槽原厂 Android（`/data` 64GiB）+ B 槽 UniXNU UEFI + Windows 11（约 150GiB）**，双向设备内自动切换。
> 版本 v1.1 ｜ 2026-12-24 ｜ 验证设备：Lenovo 小新 Pad Pro GT TB710FU，序列号 `YOUR_DEVICE_SERIAL`（adb `YOUR_ADB_SERIAL`）

---

## 第 0 章 强制约束（最高优先级，逐条遵守）

1. **逐步严格执行**：按第 6 章 Step 0 → Step 9 顺序执行。不得省略、跳过、合并、重排、改写关键步骤；不得用"等价实现""更简单的办法"替代已给定的命令、参数、LBA、GUID、文件路径或固件版本。
2. **资源需自行准备且必须验哈希**：包内工具/源码/二进制构件（`timer`/`ksud`/`xbl_s_devprg_ns.melf`/GPT 表/脚本等）一律由执行方自行下载（第 4.1 节给了来源、第 4.4 节给了 SHA256）；下载后**必须核对 SHA256**，不匹配视为"输入不满足"→停止，不得将就使用。
3. **不得自行伪造系统镜像**：原厂固件备份、Windows 11 ARM64 镜像等**必须来自真实设备备份或官方/作者发布的镜像包**（第 4.2 节）。不得从网络随意找随机文件、从其他机型移植、重新生成、伪造或占位替代；缺失时不得"先跑通其余步骤"。
4. **条件不满足必须停止并说明原因**：任一前置条件（第 3 章）、输入文件（第 4 章）、校验值（第 4.4 节）、单步验收不满足时，**立即停止**，用文字报告"缺少/不符的具体项、所在步骤、期望值、实测值"，等待使用方处理。不得猜测、不得继续下一步、不得自动尝试修复或回退方案。
5. **根目录锁定**：所有命令/脚本使用 `D:\shuaji` 绝对路径（见第 6 章开头如何建立），**必须按本文约定布局放到 `D:\shuaji`**（保持目录结构）。放到其他路径属于条件不满足，必须停止。
6. **禁止 U-Boot 绕过**：必须使用重编的 **UniXNU UEFI** 引导。禁止使用 U-Boot、fastboot 直接引导或其他第三方引导器替代。
7. **禁止触碰 `super` 分区结构与 `userdata` 数据**：除 Step 6 明确指定的 `odm` 3 个 extent 外，不得改写 `super` 任何字节；不得格式化、擦除或调整 `userdata`（64GiB）与 `windows`（约 150GiB）数据区。
8. **9008 操作须获明确授权**：任何 EDL/9008 写操作前必须确认使用方已明确授权且设备处于 9008（`VID_05C6&PID_9008`）；严禁在 **900E**（panic 内存转储模式）下刷写。
9. **失败即停**：任一步失败按第 8 章处理；凡标注"停止并回报"的场景，不得自行重试第三次或改用其他脚本。

---

## 第 1 章 目标与适用范围

### 1.1 目标
- 在 Lenovo 小新 Pad Pro GT **TB710FU** 上实现 **原厂 Android（A 槽，`/data` 固定 64GiB）+ Windows 11（B 槽，约 150GiB）** 双系统。
- 使用**重编的 UniXNU UEFI** 作为 B 槽引导器，菜单可选 Windows 11 / Android / Fastboot / Recovery / EDL 等。
- 达成**双向设备内自动切换，日常不依赖电脑、adb、9008**：
  - Windows → Android：重启进 UniXNU 菜单 → 选「Android」卡片；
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

**不适用**：其他机型、其他序列号、其他 UFS 容量或分区表、其他 Android 大版本。设备不同则 GPT 表与 LBA 不能套用——**必须停止并说明原因**。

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
  - 两套表**内嵌在固件** `Tb710fuGptTables.h`，由 `DoSlotSwitch()`（+`SetSlotA`/`DoResetSlot`）与 `DoBootWin11()` 在设备内自动写，四套 entries+header 的 CRC 预校验。

### 2.2 临时 root 切槽（Android → Windows）
未 root 的 Android 调不动 `setActiveBootSlot()`（写 LUN4 槽属性 + `bBootLunEn`）。所以用 mac 同款：
`odm` 下建 `autoslot.rc` 自启服务 + `autoslot.sh` 监听音量下长按 → `timer --conf timer.conf fake`（CVE-2026-98260 临时 fake root）→ `ksud late-load --kmi android14-6.1 --allow-shell` → `su` → `service call android.hardware.boot.IBootControl/default 1` 查当前槽 → `service call .../default 9 i32 1`（setActiveBootSlot(1)）→ `pkill -9 -x timer` + `ksud feature set su_compat 0` 关 root → `reboot`。
**不刷 `boot_a`/`init_boot_a`/系统分区**；**严禁 `rmmod kernelsu` 或 `ksud unload`**（会 panic）。

### 2.3 Windows 启动守护（防 900E 复发）
- 根因链：Android HAL `setActiveBootSlot(1)` 只写 `boot_b=0x3F`（active + tries=7，**没有 successful 位**）。Windows 驱动崩溃/强制关机后，XBL 判定 B 槽未成功启动 → 回退 LUN4 到 A 槽；此时 LUN0 又是 Windows 标准 GUID → 正是触发 PAS 的组合 → 900E 黑屏。
- 守护：`DoBootWin11()` 开头调用 `GuardWindowsSlotState()`，每次引导 Windows 前对齐四层：① LUN4 槽属性（`boot_b=0x7f` active+successful+tries=7、`boot_a=0x7a` inactive+successful）；② `bBootLunEn=2`；③ LUN0 标准 GUID 表；④ 清空 `misc` BCB。LUN4 一致时不写盘，任一步失败即中止引导。

### 2.4 信任链（AVB）
- `abl_a`/`abl_b` 用 **CN279**（只信任 AOSP testkey `2597c218…`）。`vbmeta` 必须是**完整 23 描述符**，**精简版会红字/回 fastboot**。
- `boot_b` 载体必须满足 UEFI 判定：Android v4 boot 头 `kernel_size < 4MiB`、`ramdisk_size=0`，且 AVB `rollback_index_location=3`。
- `abl_a` 在 LUN4 条目顺序早于 `abl_b`，且 PartitionDxe 不筛 `QCOM_INACTIVE`，所以实际运行的总是 `abl_a` —— 因此全程把 CN279 放 `abl_a`。

---

## 第 3 章 前置条件（缺任一项即停止）

### 3.1 主机环境（Windows x64）
Windows 10/11 x64；Git for Windows（Git Bash）、7-Zip、Python 3（可被 `python` 调用）、PowerShell 5.1+；高通 9008 驱动与 ADB 驱动；磁盘剩余空间 ≥ 25GB；设备 USB 直连；电量 ≥ 50%。

### 3.2 使用方授权与设备状态
- 使用方已**明确授权**对序列号 `YOUR_DEVICE_SERIAL` 这台设备执行 9008 刷写（会改写分区表与引导分区，存在变砖风险）。
- 设备可稳定进入 9008：冷关机（长按电源 15–20 秒）→ 按住**音量+**插 USB → 设备管理器出现 `VID_05C6&PID_9008`。
- 使用方已自行备份设备全部重要数据。

### 3.3 必须已就位的自备镜像（详见 4.2）
- 原厂固件包/备份（含 `boot_a.bin`、`vbmeta_system_a.bin` 等）；
- Windows 11 ARM64 镜像与驱动（含 `mu-p1-win11.bin` 及 `w_esp`、`windows` 分区内容）。

---

## 第 4 章 输入、输出、文件清单与下载清单

### 4.1 可直接从公开渠道下载的部分（来源 + 获取方式）
| 组件 | 公开来源 | 下载后放到 |
|---|---|---|
| edl / 刷机运行时 | `lich-wang/tb710fu-hyperos` release：`https://github.com/lich-wang/tb710fu-hyperos/releases/download/v0.0.7/TB710FU-flashkit-v0.0.7-windows-x64.zip`（含 kit Python、edl 运行时、CN279 ABL、9008 loader、Zadig） | 解压到 `D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\` |
| WoA 免解锁脚本与 testkey | `https://github.com/ZHUYAOXI/TB710FU-WOA-unlockfree`（含 `woa_unlockfree.py`、`avbtool.py`、`testkey_rsa4096.pem`/`.bin`） | `D:\shuaji\_repos\TB710FU-WOA-unlockfree\`（或 `_repos\unlockfree\...`） |
| Mu-Silicium（EDK2/Mu 构建树） | `https://github.com/Project-Silicium/Mu-Silicium`（git clone） | `D:\shuaji\_repos\Mu-Silicium\` |
| UniXNU 平台源码 | `https://github.com/limingerf/unixnu-tb710uefi`、`https://github.com/limingerf/UniXNU-tb710fu` | `D:\shuaji\_repos\unixnu_uefi_src_new\`（平台代码按下文改造） |
| UniXNU 核心包（`unixnu_core`） | `https://github.com/UniXNU/UniXNU` 等 UniXNU 官方仓库 | `D:\shuaji\_repos\unixnu_core\` |
| DarwinBoot / BootShim | `https://github.com/UniXNU/DarwinBoot` | `D:\shuaji\_repos\DarwinBoot\` |
| LLVM-MinGW 工具链（20261215 ucrt x86_64） | LLVM-MinGW releases：`https://github.com/mstorsjo/llvm-mingw/releases`（选 `llvm-mingw-20261215-ucrt-x86_64`） | `D:\shuaji\_repos\llvm-mingw-20261215-ucrt-x86_64\` |
| ADB / Fastboot | Android SDK platform-tools：`https://developer.android.com/tools/releases/platform-tools` | `D:\shuaji\work_dl\platform-tools\` |
| Python 依赖（capstone/keystone/unicorn） | `pip install capstone keystone-engine unicorn`（或 `https://pypi.org` 对应 wheel） | 放入 `D:\shuaji\work_dl\pylib\`（或系统 site-packages） |
| TimerRoot-Next / KernelSU | 参考 `ZHUYAOXI/tb710fu-dualboot` 的 `assets`（含 `timer`、`ksud`、`timer.conf`） | `D:\shuaji\work_dl\temp_root\` |

> 若某个来源当前不可访问或被删，**停止并向使用方说明哪个组件拿不到**，不要用来源不明的替代品。

### 4.2 必须由使用方自备的系统镜像（不在任何公开包内）
| 路径（相对 `D:\shuaji`） | 内容 | 来源（需真实文件，禁止伪造） |
|---|---|---|
| `_tools\flashkit\...\work\backup\YOUR_DEVICE_SERIAL-20261217-144319\` | 原厂 Android 519 全量 9008 备份（≈22GB），至少 `boot_a.bin`、`vbmeta_system_a.bin` | 自己设备用 9008 工具备份（flashkit `tb710fu.py backup` 或 unlockfree `backup`） |
| `_tools\flashkit\...\work\woa-stage\` | WoA 刷机材料：`boot_a_resign.img`、`abl_a_cn279.img`、`super_esp.raw`、`userdata.raw`、`vbmeta_a_woa_merged.img` | WoA 直刷包 `tb710fu-woa-direct-20261212.7z`（17GB，作者分享 `https://pan.quark.cn/s/715d679cdd2e`）解压，或 unlockfree `build` 生成 |
| `work_dl\build\vendor_boot_b_dtb.bin` | 从原厂 `vendor_boot_b` 提取的 DTB | 从自己设备的原厂备份提取 |
| `work_dl\build\w_esp.raw`（285MiB）+ `windows` 分区内容 + `\EFI\WOA\mu-p1-win11.bin` | Windows 11 ARM64 引导与系统 | 由使用方自备 Windows 11 ARM64 镜像构建/部署 |
| `work_dl\build\vbmeta_a_testkey.img`、`vbmeta_b_full_unixnu_v2.img`、`vbmeta_system_b_testkey.img` | 完整 23 描述符 testkey 链 vbmeta（**精简版会红屏/回 fastboot**） | 按第 2.4 节用 `testkey_rsa4096.pem` 对原厂 `vbmeta` 重签生成（或用使用方已验证的对应文件） |

> 任何镜像缺失或无法确认来源 → **停止**，不得补齐、不得占位。

### 4.3 明确排除/不需提供的（不要在公开包与仓库里找）
| 排除项 | 体积 | 说明 |
|---|---|---|
| `work_dl\build\w_esp.raw` | 285 MiB | 由使用方自备镜像构建 |
| `work_dl\build\unixnu_boot_gz.img`、`boot_b_uboot.img` 等各 100 MiB boot 镜像 | 各 100 MiB | 由 Step 2 从源码 + `boot_a_resign.img` 重建 |
| `work_dl\unixnu\SILICIUM_UEFI*.fd`、`Artifacts\SILICIUM_UEFI.fd` | 各 3 MiB | 预编译 FD，必须 Step 1 重建，禁止直接使用 |
| `work_dl\live_*.bin`、`pstoredump_*.bin`、`*_dump*`、实验脚本与日志 | 数百 MiB | 临时转储/一次性实验文件，非执行依赖 |
| Windows 11 ARM64 安装镜像、原厂完整固件包 | 数 GiB–数十 GiB | 使用方自备 |

### 4.4 执行前必须校验的 SHA256（**不提供资源包，只能靠验哈希确认拿到的是同一份**）
| 文件（放到 `D:\shuaji\` 下） | SHA256 |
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
| `work_dl\build\unixnu_boot_gz.img`（Step 2 产物） | 期望大小 100663296B；sha256 前 16 位 `b2c769d11c822f9f`（含守护版本） |
| `work_dl\build\w_esp.raw`（自备） | 期望大小 285212672B；sha256 前 16 位 `7a5a04ec0ea4694a`（本机实测参考） |

> 若使用方自行生成的镜像与上表参考值不同（如自己重签了 vbmeta），则以使用方书面提供的哈希为准，**不得自行假定其正确**。

### 4.5 使用方须自行准备的本地目录布局（Step 0 建立）
用 4.1 下载的代码/工具与 4.2 自备镜像，按下列结构放到 `D:\shuaji\`（与本文后续命令的绝对路径一致）：
```
D:\shuaji\
  work_dl\            ← 脚本、GPT 表、platform-tools、pylib、temp_root、dualboot-artifacts、build\
  _repos\             ← unixnu_uefi_src_new、Mu-Silicium、llvm-mingw、unixnu_core、DarwinBoot、TB710FU-WOA-unlockfree…
  _tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\   ← kit（含 runtime/firmware/tools；work\ 自建）
```

---

## 第 5 章 路线图与「验证密码」

### 5.1 阶段骨架
- **阶段 0 确认起点**：`adb` 确认 TB710FU、ZUXOS 1.5.04.519、`ro.boot.slot_suffix=_a`、`sys.boot_completed=1`、`verifiedbootstate=green`。不是 → 先用 9008 原厂备份恢复回单系统。
- **阶段 1 准备与校验（Step 0）**：按第 4 章备齐并校验 → 冷关机进 9008。
- **阶段 2 从源码重建引导器（Step 1–3）**：编译 UniXNU UEFI → 打 boot 载体 → 核对 GPT 表与布局。
- **阶段 3 刷入双系统（Step 4–5）**：建 A=Android / B=UniXNU+Windows 布局 → 收尾 Windows 态双 GPT → 刷入含守护的新固件。
- **阶段 4 部署 Android 侧自动切换（Step 6）**：写 `abl_a`/`init_boot_a`/`odm`/`vbmeta_a` → push 临时 root 构件 → 起 `autoslot`。
- **阶段 5 验收闭环（Step 7–9）**：Windows→Android → Android→Windows → 再跑一轮。

### 5.2 验证密码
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

> 串口读法：`COM6`，115200bps；只读命令 `help`、`diag`、`slot`。不要在菜单里乱发写操作命令。

---

## 第 6 章 执行顺序（逐步执行，每步先核前置、后核验收）

> 本章开始前先完成第 4 章：拿到代码/工具/自备镜像并按 4.4 校验、按 4.5 布局放到 `D:\shuaji\`。**校验不过就停。**

### Step 0 — 环境核对与准备
- **前置**：第 3 章全部满足；按 4.1 下载代码/工具、4.2 备齐镜像并放到 4.5 布局；已获使用方授权。
- **操作**：
  1. 确认 `D:\shuaji` 下目录与文件齐（对照 4.5）；对 4.4 表逐项 `sha256sum` 核对。
  2. 冷关机进 9008，执行 `Get-PnpDevice -PresentOnly | ? { $_.InstanceId -match 'VID_05C6&PID_9008' }` 确认 9008 就绪；若出现 `VID_05C6&PID_900E` 则为 panic 转储模式，**停止**，请用户冷关机→按住音量+重进 9008。
- **验收**：4.4 校验全部通过（或使用方书面确认）；9008 枚举为 `VID_05C6&PID_9008`。
- **失败处理**：任一不符 → 停止并回报具体缺失项。

### Step 1 — 编译 UniXNU UEFI 固件
- **前置**：Step 0 通过；`_repos\llvm-mingw-...`、`_repos\Mu-Silicium`、`_repos\unixnu_uefi_src_new` 完整。
- **操作**：
  ```bash
  cd /d/shuaji/work_dl && bash build_unixnu_win.sh
  ```
  使用 `CLANGPDB/AARCH64`，`-D TB710FU_ENABLE_UFS=0 -D FD_BASE=0xA7100000 -D FD_SIZE=0x300000`；产物 `_repos\Mu-Silicium\Build\tb710fuPkg\DEBUG_CLANGPDB\FV\SILICIUM_UEFI.fd` 复制为 `D:\shuaji\work_dl\unixnu\SILICIUM_UEFI.fd`。
- **验收**：退出码 0；`SILICIUM_UEFI.fd` 大小 **3145728 字节（0x300000）**；`Tb710fuMenu.efi` 含双 GPT 表与守护代码。
- **失败处理**：编译失败 → 停止并回报完整错误日志末 50 行；不得改用预编译 FD 或 U-Boot。

### Step 2 — 生成 B 槽 boot 引导载体
- **前置**：Step 1 通过；`boot_a_resign.img`、`vendor_boot_b_dtb.bin` 已就位。
- **操作**：
  ```bash
  python D:\shuaji\work_dl\build_unixnu_boot_gz.py
  ```
  将 `unixnu_bootshim.bin`(192B) + `SILICIUM_UEFI.fd`(3MiB) gzip 后追加 DTB，套用 `boot_a_resign.img` 的 AVB 头/salt/属性/回滚索引，用 `testkey_rsa4096.pem` 签，输出 `D:\shuaji\work_dl\build\unixnu_boot_gz.img`。
- **验收**：恰好 **100663296 字节**；`gzip roundtrip + appended dtb verified`、`built & verified` 通过；AVB hash/签名通过。
- **失败处理**：断言失败或大小不符 → 停止并回报；不得跳过 AVB 签名或换未签名镜像。

### Step 3 — 核对两套 GPT 表与分区布局
- **前置**：Step 2 通过。
- **操作**：核对 `work_dl\build` 中核心表文件与 4.4 哈希一致；核对 `layout_manifest.json` 中 LBA（附录 B）；如需从原厂头重建可运行 `python D:\shuaji\work_dl\build_layout.py`（仅当原厂头转储与当前设备一致）。
- **验收**：`userdata` `5105064..21882279`（64GiB）、`w_esp` `21882280..21951911`、`windows` `21951912..61390842`（150.45GiB）；`w_esp`/`windows` Android 态自定义 GUID、Windows 态标准 GUID；`super` 不动。
- **失败处理**：任一 LBA/GUID/哈希不符 → 停止并回报；不得手改表或 CRC。

### Step 4 — 9008 刷入基础双系统与 Windows 态 GPT
- **前置**：Step 3 通过；设备处于 9008；`abl_a_cn279.img`、`boot_a.bin`、`vbmeta_system_a.bin`、完整 vbmeta 链、`w_esp.raw`/Windows 分区内容均由使用方确认就位。
- **操作**：
  1. 若设备尚未写 Windows 分区内容，由使用方按其自备 Windows 11 ARM64 镜像与驱动完成 `w_esp`/`windows` 部署（**助手不得代劳生成镜像**）。
  2. `python D:\shuaji\work_dl\flash_macstyle_layout.py` 建立 A=Android / B=UniXNU+Windows 引导与槽位状态；随后 `python D:\shuaji\work_dl\dualboot_switch.py windows` 写最终 Windows 态双 GPT（`l4_ent_b2.bin` + `l0_ent_b.bin` + `misc` 清零 + `bBootLunEn=2`）并复位。
  3. 复位后 PC 应出现 `USB\VID_1209&PID_0001\TB710FUUEFI001`（COM6），10 秒默认倒计时后自动进入 Windows 11。
- **验收**：Windows 11 进桌面、C 盘约 150GB；无转圈超 5 分钟、未退回 UEFI 菜单、未进 9008。
- **失败处理**：转圈/退回菜单 → 停止并回报（常见原因：`w_esp`/`windows` 未用标准 GUID 或 Windows 镜像不可用）；不得用自定义 GUID 强刷。

### Step 5 — 刷入含设备内切表逻辑与守护的新 UniXNU 固件
- **前置**：Step 4 通过；用户再次确认允许 9008 写 `boot_b`。
- **操作**：用户将设备切到 9008 → 执行：
  ```bash
  python D:\shuaji\work_dl\flash_new_fw_b.py
  ```
  读 LUN0/LUN4 GPT 定位 `boot_b`，写入并逐字节/设备摘要校验 `build\unixnu_boot_gz.img`，随后写 Windows 态 LUN4/LUN0 表、清 `misc` 1MiB、设 `set_boot_lun(2)`、冷复位。
- **验收**：日志出现 `[VERIFY OK]` 与 `RESET into B slot (new UniXNU firmware)`；复位后 COM6 出现、约 10 秒自动进 Windows 桌面。
- **失败处理**：digest NAK / 校验失败 / 无限超时 → 停止并回报（先确认是否 900E 或驱动异常，不要盲刷）。

### Step 6 — 部署 A 槽 autoslot 自启与临时 root
- **前置**：Step 5 通过；`abl_a_cn279.img` 已就位；`dualboot-artifacts\artifacts\` 三个配置载荷哈希匹配 4.4。
- **操作**：
  1. 用户将设备切到 9008。
  2. 执行 `python D:\shuaji\work_dl\finish_in_device_setup.py`。按序写：`abl_a`(CN279) → `init_boot_a`(debug) → `odm` 3 extents（`super` 内 512B td 偏移 `(3032,2048)`、`(48,29616304)`、`(16,34380960)`）→ **`vbmeta_a`(autoslot，必须最后写)** → Android 态 LUN4/LUN0 GPT + `misc` 清零 + `bBootLunEn=1` → 复位；随后等 adb、push `timer`/`ksud`/`timer.conf`/`*.sh` 到 `/data/local/tmp/` 并 `setprop ctl.start autoslot`。
  3. **设备标识适配（唯一允许的改动）**：`finish_in_device_setup.py` 第 32 行与 `dualboot_switch.py` 第 66 行含原设备 adb 序列号 `YOUR_ADB_SERIAL`。仅当使用方明确确认设备就是 `YOUR_DEVICE_SERIAL` 时保持原样；否则**停止并回报**，不得擅自替换。
- **验收**：adb 就绪；`getprop ro.boot.slot_suffix` = `_a`；`/data` 64G；`w_esp`/`windows` 自定义 GUID；`getprop init.svc.autoslot` = `running`；9 路 `getevent` 监听进程正常。
- **失败处理**：vbmeta 顺序错、红字、Android 进不去或 `/data` 不是 64G → 停止并回报；**不得** rmmod kernelsu 或 `ksud unload`。

### Step 7 — 验收 Windows → Android（设备内自动）
- **前置**：当前在 Windows 桌面。
- **操作**：Windows 内重启 → 进 UniXNU 中文菜单 → 按一下音量下停止 10 秒倒计时并选中「Android」卡片 → 电源键确认（或触屏点「Android」）。
- **验收**：固件自动写 Android 态 LUN0 表 + 切 A 槽 + 清 BCB 复位；15–20s 后 Android 桌面就绪，`adb devices` 显示 `device`，`ro.boot.slot_suffix=_a`，`/data` 64G；全程未进 9008、未连串口、未用 adb 触发。
- **失败处理**：回 Windows / 红字 / 卡菜单 → 停止并回报屏幕与 COM6 输出。

### Step 8 — 验收 Android → Windows（设备内自动，无电脑/无 adb）
- **前置**：Step 7 通过，Android 桌面已解锁；**拔掉或忽略 USB，不执行任何 adb 命令**。
- **操作**：在 Android 桌面**真实长按音量下 ≥3 秒**。
- **验收**：adb 连接断开 → PC 出现 `USB\VID_1209&PID_0001\TB710FUUEFI001`（COM6，B 槽 UniXNU）→ 10s 默认倒计时自动写标准 GUID 表并加载 `EFI\WOA\mu-p1-win11.bin` → 串口消失 → 进入 **Windows 11 桌面**。
- **失败处理**：未触发 → 只读检查 `getprop init.svc.autoslot` 与 `autoslot.sh` 按键监听，不重刷；进 9008 或红字 → 停止并回报。

### Step 9 — 完整闭环复验
- 重复 Step 7 → Step 8 一遍，确认 `Windows → Android → Windows` 连续两次稳定，且全程不依赖电脑、adb、9008。
- 输出验收记录：两端系统版本、分区容量、切换耗时、是否出现 9008/红字/转圈。

---

## 第 7 章 验收标准（总表）

| # | 检查项 | 通过标准 |
|---|---|---|
| A1 | 输入齐备与校验 | 4.4 全部 SHA256 通过（或使用方书面确认） |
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

### 8.1 失败处理（按场景"停止并回报"）
| 现象 | 判断 | 处理 |
|---|---|---|
| `VID_05C6&PID_900E` | 内核 panic 内存转储，非 9008 | **停止**；冷关机→按住音量+重进 9008 |
| 9008 不识别 / 驱动异常 | 主机侧问题 | **停止**；重装 9008 驱动后重进 |
| Firehose digest NAK / 无限超时 | 横幅竞争或 USB 不稳 | **停止**；确认 `edl_session.py` 的 `install_banner_fix()`，换口/线后由用户确认重试 |
| 红字 / 无限回 fastboot | vbmeta 链不完整或 ABL 不匹配 | **停止**；核对完整 23 描述符 testkey vbmeta 与 CN279 ABL，回报日志 |
| Android 进不去或 `/data` 不是 64G | GPT 表或槽位不符 | **停止**；回报 `read_gpt` 输出，不得手改表 |
| Windows 转圈 >5 分钟或退回菜单 | `w_esp`/`windows` GUID 非标准或镜像问题 | **停止**；回报 Windows 态 LUN0 TypeGUID 与镜像来源，不得用自定义 GUID 强刷 |
| autoslot 未触发 | 服务未起或监听异常 | **停止**；只读检查 `init.svc.autoslot`/`getevent`，不得重刷 boot_a |
| 长按后直接 9008 / 黑屏不恢复 | 异常复位 | **停止**；回报最后屏幕画面与 COM6 输出 |
| 4.4 文件缺失或哈希不符 | 输入不满足 | **停止并说明原因**；严禁自行补齐系统镜像 |

### 8.2 回退原则
- 任何异常先**停止并回报**（屏幕画面 + 串口/COM6 输出 + 9008/900E/adb 枚举）。
- 900E → 冷关机→音量+进 9008；期间不要反复开机（会累计失败次数）。
- 恢复原厂单系统：用 9008 原厂备份恢复（flashkit `tb710fu.py restore`），再重新从阶段 0 开始。
- **禁止**：猜着修、用未验证的替代脚本、绕过 AVB、换回 U-Boot。

### 8.3 禁止事项
1. 禁止省略、跳过、改写、合并第 6 章任何关键步骤或命令。
2. 禁止用来源不明的工具/脚本/二进制替代 4.1 公开来源与 4.4 校验过的文件。
3. 禁止自行补齐、下载、生成、伪造 4.2/4.3 的系统镜像或占位替代。
4. 禁止在条件不满足时继续执行或"先做能做的部分"。
5. 禁止使用 U-Boot / fastboot 直接引导替代 UniXNU UEFI。
6. 禁止修改 `super` 分区结构（除 Step 6 指定 odm 3 extents）、禁止擦除/格式化 `userdata` 与 `windows`。
7. 禁止在 900E 下刷写；禁止未获用户明确授权时进入 9008 写操作。
8. 禁止刷 `boot_a`/`init_boot_a`/系统分区来"补 root"；禁止 `rmmod kernelsu` 或 `ksud unload`。
9. 禁止使用精简版 vbmeta；禁止把 Android 自定义 GUID 写进 Windows 态 GPT，或把标准 GUID 写进 Android 态 GPT。
10. 禁止把本方案 GPT 表/LBA 套用到其他设备或序列号。

---

## 第 9 章 容易踩的坑（本机实测过的）

| 坑 | 症状 | 正确做法 |
|---|---|---|
| 精简 vbmeta | 红字 / 回 fastboot / `slot-unbootable` | 用完整 23 描述符 testkey vbmeta（三个文件） |
| LUN0 用标准 GUID 给 Android | 900E 黑屏（SPSS PAS panic） | Android 态必须自定义 GUID（`l0_ent_a_custom.bin`） |
| LUN0 用自定义 GUID 给 Windows | 转圈 >5 分钟退回菜单 | Windows 态必须标准 GUID（`l0_ent_b.bin`） |
| Windows 崩溃后回退 A 槽 | 900E | `GuardWindowsSlotState()` 把 `boot_b` successful 位钉住；旧固件没有这个守护 |
| 在 900E 下刷写 | 设备无响应/变砖 | 900E ≠ 9008，严禁刷；冷关机→音量+重进 9008 |
| Firehose digest NAK / 无限超时 | 横幅竞争/USB 不稳 | `install_banner_fix()`；换口换线后由用户确认重试 |
| 换设备/序列号还套 GPT | 启动异常甚至变砖 | 停；GPT 表与 LBA 仅适用 `YOUR_DEVICE_SERIAL` |
| `rmmod kernelsu` / `ksud unload` | panic | 只能 `pkill timer` + `ksud feature set su_compat 0` |
| `getevent` 多设备 | toybox 不支持 | `autoslot.sh` 已改为逐设备后台监听 |

---

## 第 10 章 交付前自检

1. 你现在停在哪一步？该步验收项全部通过吗？证据（命令输出）贴出来。
2. 4.1 每个组件从哪里下载的、4.4 哈希是否核对通过？有没有使用来源不明或"自己补"的镜像？
3. 是否理解并写清了「双 GPT 视图 / 临时 root / 守护」的原因？
4. 设备当前槽位、`bBootLunEn`、LUN0 TypeGUID、`misc` BCB 四层状态与目标态一致吗？

---

## 附录 A — 关键构件 SHA256（执行前核对）
见第 4.4 节（完整表）。

## 附录 B — 关键常量速查
- **LUN0（4K 扇区，共 61390848）**：主表 LBA 1/2，备份表 LBA 61390847/61390843；`misc` LBA 9096（256 扇区）；`userdata` `5105064..21882279`（64GiB）；`w_esp` `21882280..21951911`（272MiB）；`windows` `21951912..61390842`（150.45GiB）。
- **LUN4**：主表 LBA 1/2，备份表 LBA 1048575/1048571；`nent=96`（LUN0 `nent=32`）。
- **TypeGUID**：Android 态 `w_esp=1e4b5f2a-9c3d-4e71-8b62-7a0d3c5e9f11`、`windows=9a7c2e44-6f18-4b3d-92a5-5d8e1c0b7f22`；Windows 态 `w_esp=c12a7328-f81f-11d2-ba4b-00a0c93ec93b`、`windows=ebd0a0a2-b9e5-4433-87c0-68b6b72699c7`。
- **UFS boot LUN**：Android=1，Windows=2。
- **菜单默认超时**：10 秒；按一下音量上/下即取消倒计时并移动焦点；电源键确认或触屏点卡片。
- **串口**：COM6 `USB\VID_1209&PID_0001\TB710FUUEFI001`，115200bps；只读命令 `help` / `diag` / `slot`。
- **镜像参考哈希**：`unixnu_boot_gz.img` sha256 前 16 位 `b2c769d11c822f9f`（含守护）；`w_esp.raw` `7a5a04ec0ea4694a`；`vbmeta_a_testkey.img` `d8363d311f3500fa`；`vbmeta_b_full_unixnu_v2.img` `7cc9592e5a0885b3`。

## 附录 C — 日常使用与应急（给最终用户）
- **Windows → Android**：Windows 重启 → UniXNU 菜单选「Android」。
- **Android → Windows**：Android 桌面长按**音量下 ≥3 秒**。
- **应急 9008**：冷关机（长按电源 15–20 秒）→ 按住音量+插 USB；**勿在 900E 下刷机**。
- **应急切回 Windows**：9008 下 `dualboot_switch.py windows`。

> 致谢与来源：`lich-wang/tb710fu-hyperos`（flashkit）、`ZHUYAOXI/TB710FU-WOA-unlockfree`、`deinthoedoka/TB710FU-WOA`、`ZHUYAOXI/tb710fu-dualboot`、`limingerf/unixnu-tb710uefi` / `limingerf/UniXNU-tb710fu`、`Project-Silicium/Mu-Silicium`、`UniXNU/UniXNU`、`UniXNU/DarwinBoot`、`mstorsjo/llvm-mingw`、AOSP avbtool 与 `android-sdk platform-tools`。

# TB710FU 双系统：从原厂单系统从零复刻指南（交付给接收方智能助手）

> **本文的起点是「原厂 ZUXOS 1.5.04.519 单系统、未做任何双系统改动」的 TB710FU。**
> 终点是 A 槽原厂 Android（`/data` 64GiB）+ B 槽 UniXNU UEFI + Windows 11（约 150GiB），双向设备内自动切换。
> 读者：拿到 `TB710FU-dualboot-repro-bundle.7z` 的另一位智能助手（下称「你」）。
> 配套：`TB710FU-DUALBOOT-TASK.md`（逐条执行手册，**必须通读并严格执行**）、`TB710FU-DUALBOOT-DESIGN.md`、`TB710FU-dualboot-bundle-manifest.txt`。
> 版本 v1.0 ｜ 2026-12-24 ｜ 验证设备序列号 `YOUR_DEVICE_SERIAL`（adb `YOUR_ADB_SERIAL`）

---

## 0. 先读这五条，再读别的

1. **起点 = 原厂单系统**。设备必须是原厂 ZUXOS 1.5.04.519、`slot=_a`、`verifiedbootstate=green`、未解锁（或至少未被本流程改过）。不是这个状态 → 先用 9008 原厂备份恢复回单系统再开始。
2. **必须通读 `TB710FU-DUALBOOT-TASK.md` 的「0. 强制约束」**：逐步执行、不得跳步、不得替换包内资源、**严禁自行补齐已排除的系统镜像**、条件不满足必须停下说明原因、解压路径锁定 `D:\shuaji`。
3. **不要「拿来就跑」**。这套方案的本质是理解「双 GPT 视图 + 临时 root 切槽」，不是盲敲命令；第 4 节讲清为什么，读完自测第 1 节三个问题再动手。
4. **一切 9008 写入前必须得到使用方明确授权**；**严禁在 900E（panic 转储）下刷写**。
5. **能停就停**：任何一个前置条件、文件哈希、单步验收不满足，立即停并报告期望值/实测值，不要自作主张修，不要"先做能做的部分"。

---

## 1. 读完要能回答的三个问题（答不上就别动手）

1. 为什么 **Windows 必须用标准 ESP/Basic Data TypeGUID**，而 **Android 必须用自定义 TypeGUID**？为什么一套 LUN0 分区表满足不了两边？
2. 为什么 Android → Windows 必须靠 **TimerRoot-Next 临时 root + KernelSU** 调 `setActiveBootSlot()`？切完槽为什么要立刻关掉 root？
3. 为什么 Windows 崩溃/强制关机后可能进 **900E 黑屏**？`GuardWindowsSlotState()` 的四层守护怎么防的？

（答案就在第 4 节；第 3 题是新加的，早期版本没有。）

---

## 2. 你拿到什么、必须先有哪些输入

### 2.1 资源包（解压到 `D:\shuaji\`，保持目录结构）
`TB710FU-dualboot-repro-bundle.7z`（327 MiB / 40929 文件）+ `TB710FU-dualboot-bundle-manifest.txt`。包内含：
- 核心脚本 `work_dl\*.py`、两套 GPT 表 `work_dl\build\l0_*.bin|l4_*.bin`、`layout_manifest.json`、`build_hashes.json`、`unixnu_bootshim.bin`；
- UniXNU 平台源码 `_repos\unixnu_uefi_src_new\`（含 `Tb710fuGptTables.h` / `Tb710fuMenu.c` / `Tb710fuJump.S` / `Tb710fuUfsDxe.c`）、Mu-Silicium（不含 `Build\`）、llvm-mingw 工具链、`unixnu_core`、`DarwinBoot`、参考仓库；
- flashkit 的 `runtime\`、`firmware\`、`tools\`（含 `xbl_s_devprg_ns.melf` loader、kit Python）；`platform-tools\`、`pylib\`；
- `temp_root\`（`timer`、`ksud`、`timer.conf`、`*.sh`、两枚 APK）、`dualboot-artifacts\`（`odm_autoslot_data.img`、`init_boot_debug.img`、`vbmeta_autoslot.img`）。

### 2.2 使用方必须自备（包内**没有**，你只核对不补齐）
| 路径 | 内容 | 用于 |
|---|---|---|
| `_tools\flashkit\...\work\backup\YOUR_DEVICE_SERIAL-20261217-144319\` | 原厂 Android 519 全量 9008 备份（≈22GB；至少 `boot_a.bin`、`vbmeta_system_a.bin`） | 回原厂 + 生成 vbmeta |
| 同上 `...\work\woa-stage\` | WoA 刷机材料：`boot_a_resign.img`、`abl_a_cn279.img`、`super_esp.raw`、`userdata.raw`（28GiB）、`vbmeta_a_woa_merged.img` | Step 2–4 |
| Windows 11 ARM64 镜像 | `w_esp`/`windows` 分区内容、`\EFI\WOA\mu-p1-win11.bin` | 进 Windows |
| KB/ABL/loader | 包内已有；**原厂 ABL 若需要 CN279 则在 `woa-stage\abl_a_cn279.img`** | 信任链 |

**如果使用方拿不出原厂备份或 Windows 镜像 → 直接停止并说明缺哪一项**（任务书强制约束 3）。

### 2.3 环境
Windows 10/11 x64；Git Bash、7-Zip、Python 3、PowerShell；9008 驱动 + ADB 驱动；磁盘空闲 ≥ 25GB；USB 直连；电量 ≥ 50%。

---

## 3. 完整路线图（从原厂单系统出发）

> 每一行的**命令**与**验收**细节以 `TB710FU-DUALBOOT-TASK.md` 第 5 章（Step 0–9）为准，这里给的是「从原厂起步」的骨架与因果关系。

### 阶段 0：确认起点（就是原厂单系统）
用 `adb` 确认设备是 TB710FU、ZUXOS 1.5.04.519、`ro.boot.slot_suffix=_a`、`sys.boot_completed=1`。若不是（已经是别的状态），**先恢复原厂**（见第 7 节），再开始。

### 阶段 1：准备与校验（Step 0）
解压资源包到 `D:\shuaji\` → `7z t` 校验 → 核对 manifest 与自备文件 → 冷关机进 9008（`VID_05C6&PID_9008`）。
- 若枚举出的是 `VID_05C6&PID_900E` → **停下**，让用户冷关机→按住音量+重进 9008。
- 冷关机：长按电源 15–20 秒 → 按住**音量+**插 USB。

### 阶段 2：从源码重建引导器（Step 1–2）
- **Step 1 编译 UniXNU UEFI**：`cd /d/shuaji/work_dl && bash build_unixnu_win.sh` → 产物 `SILICIUM_UEFI.fd`（**必须 3145728 字节**）复制为 `work_dl\unixnu\SILICIUM_UEFI.fd`。**必须重编**，禁止用预编译 FD 或 U-Boot。
- **Step 2 打 B 槽 boot 载体**：`python D:\shuaji\work_dl\build_unixnu_boot_gz.py` → `build\unixnu_boot_gz.img`（**必须 100663296 字节**，AVB 验签通过，sha256 前 16 位 `b2c769d11c822f9f`）。它把 `BootShim(192B)+FD(3MiB)` gzip 后追加 DTB，套用 `boot_a_resign.img` 的 AVB 头/salt/属性/回滚索引，用 `testkey_rsa4096.pem` 签。
- **Step 3 核对 GPT 表**：`userdata` `5105064..21882279`（64GiB）、`w_esp` `21882280..21951911`、`windows` `21951912..61390842`；确认两套表的 TypeGUID 与 CRC。

### 阶段 3：刷入双系统（Step 4–5）
- **Step 4**：`flash_macstyle_layout.py`（A=原厂 Android 519 + CN279 ABL；B=UniXNU boot_b + 完整 23 描述符 testkey vbmeta_b；LUN4/LUN0 切到 Windows 态）→ `dualboot_switch.py windows` 收尾 → 复位后 COM6 出现、10s 自动进 Windows。
  - 使用方如果还没把 `w_esp`/`windows` 分区内容写进去，需先按其自备 Windows 镜像部署（`flash_dualboot.py` 的 28GiB `userdata.raw` 写入流程可复现，但**不得由你生成镜像**）。
- **Step 5**：`flash_new_fw_b.py` 把**含设备内切表 + 守护**的新固件刷入 `boot_b`，逐字节校验。

### 阶段 4：部署 Android 侧自动切换（Step 6）
- `finish_in_device_setup.py` 一步完成：写 `abl_a`(CN279) → `init_boot_a`(debug) → `odm` 3 extents → `vbmeta_a`(autoslot，**必须最后写**) → Android 态 GPT → 复位 → 等 adb → push `timer`/`ksud`/`timer.conf`/`*.sh` 到 `/data/local/tmp/` → `setprop ctl.start autoslot`。
- **唯一允许的适配**：`finish_in_device_setup.py` 第 32 行与 `dualboot_switch.py` 第 66 行的 adb 序列号 `YOUR_ADB_SERIAL`。仅当使用方明确确认设备就是 `YOUR_DEVICE_SERIAL` 时保持原样；否则**停下回报**，不得擅自替换。

### 阶段 5：验收闭环（Step 7–9）
- Step 7 Windows → Android：Windows 重启 → UniXNU 菜单选「Android」→ 15–20s 进 Android，不用电脑/adb/9008。
- Step 8 Android → Windows：桌面**长按音量下 ≥3 秒** → adb 断开 → COM6 出现 → 10s 倒计时进 Windows 桌面。
- Step 9：再跑一轮，确认连续两次稳定。

---

## 4. 原理（为什么必须这么做）—— 也是防止被「简化方案」带偏的锚

### 4.1 双 GPT 视图（最核心）
- 高通 **XBL/TZ PAS** 在 Android 启动路径上校验分区表：`w_esp` 用标准 ESP GUID、`windows` 用与 `modem_a` 相同的 Basic Data GUID → 触发 PAS 鉴权失败 → kernel SPSS panic（症状：开机进 **900E 黑屏**）。
- **Windows 又必须** `w_esp`=标准 ESP `c12a7328-f81f-11d2-ba4b-00a0c93ec93b`、`windows`=Basic Data `ebd0a0a2-b9e5-4433-87c0-68b6b72699c7` 才能挂载分区。
- **结论**：单套 LUN0 表无解。必须：
  - Android 态：`l0_ent_a_custom.bin`（`w_esp`=`1e4b5f2a-9c3d-4e71-8b62-7a0d3c5e9f11`，`windows`=`9a7c2e44-6f18-4b3d-92a5-5d8e1c0b7f22`）+ `l4_stock_ent.bin` + `bBootLunEn=1`；
  - Windows 态：`l0_ent_b.bin`（标准 GUID）+ `l4_ent_b2.bin` + `bBootLunEn=2`；
  - 两套表**已内嵌固件** `Tb710fuGptTables.h`，由 `DoSlotSwitch()`（+`SetSlotA`/`DoResetSlot`）与 `DoBootWin11()` 在设备内自动写，四套 entries+header 的 CRC 预校验。

### 4.2 临时 root 切槽
未 root 的 Android 调不动 `setActiveBootSlot()`（写 LUN4 槽属性 + `bBootLunEn`）。所以用 mac 同款：`odm` 下建 `autoslot.rc` 自启服务 + `autoslot.sh` 监听音量下长按，触发后 `timer --conf timer.conf fake`（CVE-2026-98260 临时 fake root）→ `ksud late-load --kmi android14-6.1 --allow-shell` → `su` → `service call android.hardware.boot.IBootControl/default 1` 查当前槽 → `service call .../default 9 i32 1`（setActiveBootSlot(1)）→ `pkill -9 -x timer` + `ksud feature set su_compat 0` 关 root → `reboot`。**不刷 `boot_a`/`init_boot_a`/系统分区**，**严禁 `rmmod kernelsu` 或 `ksud unload`**（会 panic）。

### 4.3 Windows 启动守护（2026-12-24 新增，防 900E 复发）
- 根因链：Android HAL `setActiveBootSlot(1)` 只写 `boot_b=0x3F`（active + tries=7，**没有 successful 位**）。Windows 驱动崩溃/强制关机后，XBL 判定 B 槽未成功启动 → 回退 LUN4 到 A 槽；此时 LUN0 又是 Windows 标准 GUID → 正是触发 PAS 的组合 → 900E 黑屏。
- 守护：`DoBootWin11()` 开头调用 `GuardWindowsSlotState()`，每次引导 Windows 前对齐四层：
  1. **LUN4 槽属性**（`boot_b=0x7f` active+successful+tries=7、`boot_a=0x7a` inactive+successful；LUN4 Windows 表也内嵌在 `Tb710fuGptTables.h`）；
  2. `bBootLunEn = 2`；
  3. LUN0 标准 GUID 表；
  4. 清空 `misc` BCB。
- LUN4 一致时不写盘（避免磨损），任一步失败即中止引导。目标：`boot_b` 的 successful 位始终为 1，XBL 不会回退 A 槽。

### 4.4 信任链（AVB）
- `abl_a`/`abl_b` 用 **CN279**（只信任 AOSP testkey `2597c218…`）。`vbmeta` 必须是**完整 23 描述符**（`vbmeta_a_testkey.img` / `vbmeta_b_full_unixnu_v2.img` / `vbmeta_system_b_testkey.img`），**精简版会红字/回 fastboot**。
- `boot_b` 载体必须满足 UEFI 判定：Android v4 boot 头 `kernel_size < 4MiB`、`ramdisk_size=0`，且 AVB `rollback_index_location=3`。
- `abl_a` 在 LUN4 条目顺序早于 `abl_b`，且 PartitionDxe 不筛 `QCOM_INACTIVE`，所以实际运行的总是 `abl_a` —— 因此 `dualboot` 始终把 CN279 放 `abl_a`。

---

## 5. 从 0 复刻的「验证密码」——每一步怎么知道你做对了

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

> 串口读法：`COM6`，115200bps。只读命令 `help`、`diag`、`slot`。**不要**在菜单里乱发写操作命令。

---

## 6. 容易踩的坑（本机实测过的）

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

## 7. 失败与回退（严格按 `TB710FU-DUALBOOT-TASK.md` 第 7 章）

- 任何异常先**停止并回报**（屏幕停在哪个画面 + 串口/COM6 输出 + 9008/900E/adb 枚举状态）。
- 900E → 冷关机→音量+进 9008，让用户确认；期间**不要开机反复尝试**（会累计失败次数）。
- 恢复原厂单系统：用 9008 原厂备份恢复（`README-RESTORE.md` / flashkit `tb710fu.py restore`），再重新从阶段 0 开始。
- **禁止**：猜着修、用未验证的替代脚本、绕过 AVB、换回 U-Boot。

---

## 8. 交付前自检（回答给使用方）

1. 你现在停在哪一步？该步验收项全部通过吗？证据（命令输出）贴出来。
2. 有没有任何一步用了包外资源或"自己补"的镜像？没有。
3. 是否理解并写清了「双 GPT 视图 / 临时 root / 守护」的原因？
4. 设备当前槽位、`bBootLunEn`、LUN0 TypeGUID、`misc` BCB 四层状态与目标态一致吗？

---

## 9. 现在就去做

1. 读 `TB710FU-DUALBOOT-DESIGN.md` → 读 `TB710FU-DUALBOOT-TASK.md`（**尤其第 0 章强制约束与第 4.3/第 5 章**）→ 回到本文第 3 节按阶段推进。
2. 每完成一个 Step，先贴出该步验收证据，再进下一步。
3. 任一条不满足：**停，报告期望值 vs 实测值**。

---

### 附录：关键常量速查
- **LUN0**（4K 扇区，共 61390848）：主表 LBA 1/2，备份 61390847/61390843；`misc` 9096（256 扇区）；`userdata` `5105064..21882279`（64GiB）；`w_esp` `21882280..21951911`（272MiB）；`windows` `21951912..61390842`（150.45GiB）。
- **LUN4**：主表 1/2，备份 1048575/1048571；`nent=96`（LUN0 为 32）。
- **TypeGUID**：Android 态 `w_esp=1e4b5f2a-9c3d-4e71-8b62-7a0d3c5e9f11`、`windows=9a7c2e44-6f18-4b3d-92a5-5d8e1c0b7f22`；Windows 态 `w_esp=c12a7328-f81f-11d2-ba4b-00a0c93ec93b`、`windows=ebd0a0a2-b9e5-4433-87c0-68b6b72699c7`。
- **bBootLunEn**：Android=1，Windows=2。
- **串口**：COM6 `USB\VID_1209&PID_0001\TB710FUUEFI001`，115200bps。
- **镜像参考哈希**：`unixnu_boot_gz.img` sha256 前 16 位 `b2c769d11c822f9f`（含守护）；`w_esp.raw` `7a5a04ec0ea4694a`；`vbmeta_a_testkey.img` `d8363d311f3500fa`；`vbmeta_b_full_unixnu_v2.img` `7cc9592e5a0885b3`。

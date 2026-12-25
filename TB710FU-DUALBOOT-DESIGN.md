# TB710FU 基于 UniXNU UEFI 的 Windows 11 + Android 16 双系统方案（64GB 安卓预留）

> 整理日期：2026-12-23
> 目标设备：联想小新 Pad Pro GT（**TB710FU**，SM8650 / SM8650Q-AB，8+256，`SM8650_8+256_61`，HWID `003050e100400000`）
> 当前设备状态（据 `README-文件说明.md`）：原厂 **ZUXOS 1.5.04.519** 单系统（Android 16），槽位 `_a`，BL 锁定，`verifiedbootstate=green`，`/data` 约 215 GiB 已加密，`boot_completed=1`，adb 可用。
> 本方案为**设计与实施蓝图**（未对真机执行写入）。全程修改需走 **9008（EDL）+ Firehose**，不要依赖 `fastboot flash` / `fastboot set_active`（BL 锁定会被拒）。

---

## 一、实施范围

### 1.1 目标

1. 用 **UniXNU UEFI（`limingerf/unixnu-tb710uefi` 的中文触控/按键/CDC 菜单）**作为整机默认启动菜单与系统选择器。
2. 双系统共存且互不破坏文件系统：
   - **Android 16（ZUXOS 519）**固定在槽位 **A（`_a`）**，用户数据分区 **`userdata` 固定预留 64 GiB**（见第三节对“64GB”口径的说明），`super` 保持原厂 19 GiB 不动。
   - **Windows 11 ARM64（WoA）** 获得 LUN0 上除 Android 固定占用外的**全部剩余可用空间**（本方案约 **150.21 GiB** NTFS C:），外加一个独立的 Windows ESP 分区 **`w_esp`（512 MiB FAT32）**。
3. 保持 **Bootloader 锁定**，沿用两个仓库已实机验证的信任链：**CN 17.0.04.279 ABL（信任 AOSP `testkey_rsa4096`）+ testkey 重签的 `vbmeta` / `boot`**。
4. 实现闭环切换：
   - 任意重启默认回到 **UniXNU UEFI 菜单**，菜单默认项超时进 **Windows**；
   - 菜单选「启动安卓」（或 CDC 串口发 `android`）→ 切活动槽到 A、`bBootLunEn=1`、复位 → 进 Android；
   - Android 开机完成后由后台驻留机制自动把活动槽切回 B（UEFI 槽），随后**关闭 su**、恢复 SELinux Enforcing → 之后在 Android 内任何重启都回到 UniXNU 菜单（默认进 Windows）。
5. 保留 UEFI 菜单里的 EDL 9008 / 引导器 Fastboot 维护入口，保证能自助进 9008 恢复。

### 1.2 不在范围内 / 非目标

- **不解锁 BL**、不改 `devinfo` 解锁状态、不碰 `persist / modemst1 / modemst2 / fsg / fsc / keystore / frp / ssd / secdata / uefivarstore / cdt / ddr / proinfo` 的内容。
- 不把 **macOS / `unixnu` APFS 根分区**纳入本方案（那是 `tb710fu-dualboot` 原方案的目标；本方案把 B 槽定位为 **UniXNU UEFI 引导器槽 + Windows 启动链**）。
- 不直接让 UniXNU UEFI（为 macOS 调优的 Mu 配置）直接 `LoadImage` 启动 `bootmgfw.efi` 而不经过 WoA Mu 环境——Windows 依赖 WoA Mu UEFI 的 ACPI DSDT/PPTT/SMBIOS/内存映射，必须走 WoA Mu 链路。
- 不支持 OTA 系统更新（Android OTA 会改 `super`/`boot`/`vbmeta`，Windows Update 会破坏 WoA 驱动与 BCD）。

### 1.3 已实机验证事实 vs 本方案新引入工程项

| 模块 | 来源与验证状态 |
|---|---|
| 锁 BL 下 CN279 ABL + testkey `vbmeta`/`boot` 启动链 | 已在本机实机验证（`TB710FU-WOA-unlockfree`，`verifiedbootstate=green`） |
| UniXNU UEFI 中文菜单、显示、触控、按键、CDC 串口、LUN4 切槽 + `bBootLunEn` 切换 + 菜单「启动安卓」 | 已在同机 B 槽实机验证（`unixnu-tb710uefi` README 与 `tb710fu-dualboot`） |
| UEFI 内识别 UEFI 槽（`boot_x` 为裸 `_FVH` 或 `ANDROID!` v4 且 `kernel_size<4MiB, ramdisk_size=0`）并自动算“另一槽为安卓槽” | 源码已确认（`Tb710fuSlotDetectUefiSlot` / `GetAndroidSlot`），本方案采用 UEFI=`_b`、安卓=`_a`，无需互换分区名 |
| **UniXNU UEFI 直接加载 LUN0 上的 `w_esp` FAT 并链式启动 WoA Mu UEFI** | **本方案新增工程项**：原版 `Tb710fuUfsDxe` 只发布自定义 GUID 的 BlockIo，`Tb710fuMenu` 的 `path` 不执行，需要补一个小型 BlockIo 桥驱动 + Windows 启动动作/EFI 小程序 |
| Android 64 GiB `userdata` + LUN0 新建 `w_esp`/`windows` 的 GPT 重排 | 本方案新增工程项（基于本机备份 GPT 精确计算 LBA，EDL 写入 + 双份 CRC 重算 + 读回校验） |
| Android 内自动把活动槽切回 B 并关 root（TimerRoot → KSU late-load → HAL → `su_compat 0`） | 已在同机实机验证（`tb710fu-dualboot`），本方案沿用其 `_a` 安卓 / `_b` UEFI 方向（`i32 1` 参数正好不变） |

---

## 二、总体架构与启动状态机

### 2.1 槽位分工（不执行 A/B 分区名互换）

`tb710fu-dualboot` 之所以用 `swap_slot_names.py` 互换名字，是因为它的 macOS 安装包曾把 Android 塞进 `_b` 导致 Android 519 在 `_b` 名下起不来。**本机当前 Android 519 本来就在 `_a` 且正常启动**，因此：

- **直接保留 Android 在 `_a`**（`boot_a`、`vendor_boot_a`、`init_boot_a`、`dtbo_a`、`vbmeta_a`、`vbmeta_system_a`、`abl_a`…）；
- **UniXNU UEFI 放在 `_b`**（`boot_b` = UEFI 启动镜像；`abl_b` = CN279 ABL；`vbmeta_b` = testkey 重签版）；
- **不运行 `swap_slot_names.py`**，避免 `vbmeta_system_a/b` 换位、GUID 对调和后续脚本注释与代码槽位语义漂移带来的混乱。

### 2.2 启动链

```
上电 / 复位
  └─ UFS bBootLunEn 决定从哪个 XBL 启动：
       ├─ bBootLunEn = 2（B 槽活动，默认驻留）
       │    └─ LUN2 xbl_b → LUN4 abl_b（CN279 ABL，信任 testkey）
       │         → 验证 vbmeta_b（testkey 签，boot 链公钥=testkey，rollback location=3）
       │         → 引导 boot_b（UniXNU UEFI）
       │              ├─ 中文菜单 Tb710fuMenu（默认 timeout 到期 → Windows 动作）
       │              ├─ 选「启动安卓」/ 串口 android：
       │              │    Tb710fuSlotSetActive(A)（写 GPT attrs + UFS bBootLunEn=1）
       │              │    + 清 misc BCB + 冷复位 → 走下面 B 分支
       │              └─ 选 Windows / 超时默认 Windows：
       │                   ① WoaEspBridgeDxe 让 LUN0 的 GPT 分区以标准 EFI_BLOCK_IO_PROTOCOL 发布
       │                      → PartitionDxe/Fat.inf 挂载 w_esp（FAT SimpleFileSystem），
       │                        并暴露 windows 分区 BlockIo（供 Windows Boot Manager 读取 NTFS）
       │                   ② 执行 WoaPrep（UEFI 版 woa_prep）：修 w_esp/windows TypeGUID，
       │                      回填 BCD 三个 sentinel GUID，刷新 _b 槽重试/成功位（不动 super/userdata 类型）
       │                   ③ LoadImage/StartImage w_esp 上的小型 PE32+ 引导器 \EFI\UniXNU\woa_boot.efi
       │                      → 读 \EFI\WOA\mu-p1-win11.bin（BootShim+FD）到 0x980100000、win11_clear 清暂存区
       │                      → ExitBootServices → 跳 BootShim（x0 = FDT）→ FD 复制到 0xA7100000
       │                   ④ WoA Mu UEFI（Windows ACPI/PPTT/SMBIOS）→ \EFI\BOOT\BOOTAA64.EFI（即 bootmgfw.efi）
       │                      → 读 w_esp 上的 BCD → 按 GUID 找到 windows 分区 → Windows 11 ARM64
       │
       └─ bBootLunEn = 1（A 槽活动）
            └─ LUN1 xbl_a → LUN4 abl_a（CN279 ABL）→ 验证 vbmeta_a → 引导 boot_a（原厂 Android 519 内核，testkey 重签 footer）
                 → Android 启动（ro.boot.slot_suffix=_a）
                 → sys.boot_completed=1 后约 10~20s：odm autoslot → TimerRoot → KSU late-load
                   → boot HAL setActiveBootSlot(1)（B 槽）→ UFS bBootLunEn 同步为 2
                   → 杀 timer/rootd → ksud feature set su_compat 0 → SELinux Enforcing
                 → 此后用户任何重启：回到 bBootLunEn=2 分支（UniXNU 菜单）
```

> 为什么 `w_esp` 上的 `\EFI\BOOT\BOOTAA64.EFI` 可以直接被 Mu BDS 兜底加载？
> 已检查本地 `work\woa-stage\super_esp.raw`（FAT32，4K 扇区，272 MiB），其内部同时包含：
> `/EFI/BOOT/BOOTAA64.EFI`（3,120,648 B）、`/EFI/Microsoft/Boot/bootmgfw.efi`（3,120,648 B，二者等大）、`/EFI/Microsoft/Boot/BCD`（12,288 B）、字体与 `BOOT.STL`、`/EFI/WOA/mu-p1-win11.bin`（4,194,416 B）。
> `BOOTAA64.EFI` 与 `bootmgfw.efi` 大小完全一致（同为 Windows Boot Manager），因此 BDS 默认可移动介质回退项 `\EFI\BOOT\BOOTAA64.EFI` 也会启动 Windows Boot Manager。

---

## 三、分区分配方案

### 3.1 口径说明（重要）

LUN0 总扇区数 = **61,390,848**（逻辑扇区 **4096 B**），GPT `first_usable_lba = 6`，`last_usable_lba = 61,390,842`（已直接从本机备份 `gpt_main0.bin` 头部偏移 40/48 核实），`NumberOfPartitionEntries = 32`、`SizeOfPartitionEntry = 128`（分区项在 LBA 2，LUN0 现用 14 项，新增 2 项完全够用）。

“安卓固定预留 64GB”按**安卓用户数据分区 `userdata` = 64 GiB（68,719,476,736 字节 = 16,777,216 扇区）**作为主方案（这也是用户在安卓“设置-存储”里看到的容量主体）。其余安卓系统本身还有：

- `super` = 19 GiB（存放 system / vendor / product / odm 等逻辑分区）；
- `metadata` = 64 MiB、`rawdump` = 256 MiB、`pstoredump` = 128 MiB（保留原厂位置，避免 Android 挂载/加密元数据异常）；
- LUN0 前部 `proinfo/persist/misc/keystore/frp` 等固定分区位置不动。

若用户本意是「安卓总共（含 super/metadata）只占 64 GB」或「十进制 64,000,000,000 字节」，见 3.4 调整参数（只需改 `userdata` 尾 LBA，`w_esp`/`windows` 依次顺延，Windows 仍拿全部剩余空间）。

### 3.2 推荐 LUN0 GPT 布局表（主方案：`userdata` = 64 GiB）

所有未列出的原有分区（`proinfo 6..773`、`lenovolock 774..901`、`ssd 902..903`、`persist 904..9095`、`misc 9096..9351`、`keystore 9352..9479`、`frp 9480..9607`）**起始/结束 LBA、TypeGUID、UniqueGUID、属性全部保持原厂不变**。

| GPT 名称 | 起始 LBA | 结束 LBA（含） | 扇区数 (4KiB) | 字节数 | 容量 (GiB) | Type GUID | Unique Partition GUID 策略 |
|---|---:|---:|---:|---:|---:|---|---|
| `super` | 9,608 | 4,990,343 | 4,980,736 | 20,401,094,656 | 19.0000 | `89a12de1-5e41-4cb3-8b4c-b1441eb5da38`（原厂，勿改 ESP！） | 不变（`4761bc27-…`），内容刷回备份原厂 `super.bin` |
| `vbmeta_system_a` | 4,990,344 | 4,990,359 | 16 | 65,536 | — | 不变 | 不变，位置不动，原属性（byte54=0x04）保留 |
| `vbmeta_system_b` | 4,990,360 | 4,990,375 | 16 | 65,536 | — | 不变 | 不变，位置不动 |
| `metadata` | 4,990,376 | 5,006,759 | 16,384 | 67,108,864 | 0.0625 | 不变（`988a98c9-…`） | **保留分区项**（勿像 WoA 单系统那样删 GPT 项），首次刷机清空 64 MiB 内容让安卓重建 |
| `rawdump` | 5,006,760 | 5,072,295 | 65,536 | 268,435,456 | 0.25 | 不变 | 不变（保留，避免无意义移动） |
| `pstoredump` | 5,072,296 | 5,105,063 | 32,768 | 134,217,728 | 0.125 | 不变 | 不变（保留） |
| `userdata`（Android `/data`） | 5,105,064 | **21,882,279** | **16,777,216** | **68,719,476,736** | **64.0000** | `1b81e7e6-f50d-419b-a739-2aeef8da3335`（原厂） | 保持原 UniqueGUID `fcc7c2a7-013a-af51-1e11-dfc629cb2447`；内容不预写旧数据镜像（清零前 64 MiB，让 init 首次自格式化为加密 FBE 文件系统） |
| `w_esp`（Windows ESP） | **21,882,280** | **22,013,351** | **131,072** | **536,870,912** | **0.5000**（512 MiB） | ESP `C12A7328-F81F-11D2-BA4B-00A0C93EC93B` | **新生成并永久固定的 UUID**（记录入 manifest，之后严禁每次重新随机） |
| `windows`（Windows NTFS C:） | **22,013,352** | **61,390,842** | **39,377,491** | **161,290,203,136** | **150.2132** | Basic Data `EBD0A0A2-B9E5-4433-87C0-68B6B72699C7` | **新生成并永久固定的 UUID**（写入 manifest；BCD `win` 设备指向它） |

- 空闲间隙：`userdata`→`w_esp`→`windows` 三者首尾相接，**零空洞**；`windows` 尾 LBA 正好等于 `last_usable_lba`（61,390,842），不侵占末尾备份 GPT（61,390,843..61,390,847）。
- 容量账：安卓侧固定占用（`super` 19 + `metadata/rawdump/pstoredump` 0.4375 + `userdata` 64）≈ **83.44 GiB**（另有头部 ~19 MiB 小分区），Windows 侧拿到 **`w_esp` 0.5 GiB + `windows` 150.21 GiB ≈ 150.71 GiB** 全新可用空间。
- 磁盘 GPT Header `Disk GUID` 保持原厂 `3ac158ba-81dc-932c-fa9b-2407e7db62d3`（BCD `disk` 设备引用它；若改动，必须同步回填 BCD 的 disk GUID）。

### 3.3 其他 LUN 与 LUN4 槽位分区

- **LUN1 / LUN2**：**完全不改 GPT 与内容**。它们分别是 UFS Boot LUN A（`bBootLunEn=1`，含 `xbl_a`）和 UFS Boot LUN B（`bBootLunEn=2`，含 `xbl_b`）。切槽必须同时改 `bBootLunEn`（`setbootablestoragedrive 1/2` 或 UEFI/HAL 的 SetBootLun），否则必进 fastboot。
- **LUN4**：保留原厂全部 73 个分区的位置与名字（**不互换名字**），只改内容/属性：
  - `abl_a`（LBA 95238）和 `abl_b`（LBA 437686）：**都写入 CN279 ABL 补零 1 MiB 镜像**（本地 `woa-stage\abl_a_cn279.img`，SHA256 `6cfa16e6…`）。原因：B 槽从 `bBootLunEn=2` 启动时走 `xbl_b → abl_b`，若 `abl_b` 仍是只认联想原钥匙的 519 ABL，则 testkey 签的 `vbmeta_b` 会验证失败。
  - `vbmeta_a`（LBA 136634）：以备份 `vbmeta_a.bin` 的 **23 个描述符**为底，仅把 `boot` 链公钥换成 testkey（`rollback_index_location=3`），其余描述符原样保留，整表用 testkey 重签（`flags=0`，顶层 `rollback_index`/`rollback_index_location` 沿用原厂）。
  - `vbmeta_b`（LBA 479082）：同样用备份 `vbmeta_b.bin` 描述符构建 testkey 重签版（`boot` 链公钥 → testkey，`rollback_index_location=3`）。
  - `boot_a`（LBA 112006，96 MiB）：**用原厂 519 `boot_a.bin` 内核原样内容**（绝不能用 `woa-stage\boot_a_resign.img`——那是 WoA 的 U-Boot！），去掉旧 footer 后用 testkey 重签：`partition_size=100663296`、`partition_name=boot`、沿用原 footer 的 salt/props、`rollback_index=1736035200`（location 3）。
  - `boot_b`（LBA 454454，96 MiB）：UniXNU UEFI 启动镜像（Android boot v4 头：`kernel` 为 UEFI FD / FD 封装，`kernel_size < 4 MiB` 且 `ramdisk_size = 0` —— 3,145,728 B 的 `SILICIUM_UEFI.fd` 满足 `Tb710fuSlotDetectUefiSlot` 的识别条件；用 testkey `add_hash_footer` 签名，`rollback_index=1736035200`、`--rollback_index_location 3`、`--partition_name boot`、salt/props 取原厂 boot 描述符一致值）。
  - `vendor_boot_a / init_boot_a / dtbo_a / vendor_boot_b / init_boot_b`：全部保持**原厂未改内容**（它们由 `vbmeta_a`/`vbmeta_b` 中原有的 hash 描述符校验，不改内容就不需要改摘要；Windows 链路不依赖 `vendor_boot_b`）。
  - `misc`（LUN0 LBA 9096）：清零 1 MiB（本机 `misc` 无 `bootloader_control`，ABL 只看 GPT 槽位属性位）。

### 3.4 “64GB”口径备选换算

| 口径 | `userdata` 扇区数 / 起止 LBA | `w_esp` 起止 LBA | `windows` 起止 LBA 与容量 |
|---|---|---|---|
| **主方案：`userdata` = 64 GiB** | 16,777,216 扇区；5,105,064..21,882,279 | 21,882,280..22,013,351 | 22,013,352..61,390,842；39,377,491 扇区 = **150.213 GiB** |
| `userdata` = 十进制 64 GB（64,000,000,000 B） | 15,625,000 扇区；5,105,064..20,730,063 | 20,730,064..20,861,135 | 20,861,136..61,390,842；40,529,707 扇区 = **154.609 GiB** |
| 「安卓总占用 ≤ 64 GiB（含 19.4375 GiB 的 super/metadata/dump）」 | `userdata` = 44.5625 GiB（按 44.5 GiB 取整 = 11,665,408 扇区，则起止 5,105,064..16,770,471） | 16,770,472..16,901,543 | 16,901,544..61,390,842 ≈ **167.6 GiB** |

### 3.5 写入镜像材料与现有 `woa-stage` 的复用/禁用清单

本地 `work\woa-stage\` 已有材料可直接复用，但必须注意它们原本是按 **WoA 单系统（super 变 ESP、userdata 变 C 盘）**准备的：

| 现有文件 | 能否复用 | 用法与注意事项 |
|---|---|---|
| `abl_a_cn279.img`（1 MiB） | ✅ 复用 | 同时写入 `abl_a` 与 `abl_b` |
| `super_esp.raw`（272 MiB FAT32，`285,212,672` B = 69,632 扇区） | ✅ 复用内容 | 里面已有 `mu-p1-win11.bin`、BCD、BOOTAA64.EFI 及字体。写进 512 MiB `w_esp` 有两种方式：① 省事法：把 `w_esp` 大小直接定为 **69,632 扇区（272 MiB）**，整镜像 raw 直写即可，`windows` 相应前移到 `21,882,280+69,632 = 21,951,912`（剩余全归 `windows`，容量仍约 150.5 GiB）；② 512 MiB 法：用 FAT 工具把 272 MiB FAT 扩容到 512 MiB（或 `mkfs.fat` 新建 512 MiB 4Kn FAT32 后把上述文件完整拷入并保留目录结构），推荐 512 MiB 法便于放 `woa_boot.efi` 和日志工具 |
| `userdata.raw`（28 GiB NTFS，`30,064,771,072` B） | ✅ 复用（**写到 `windows` 分区，绝不写 `userdata`**） | 用 EDL 写到 `windows` 起始 LBA（22,013,352）即可。它自带跳过 OOBE、Administrator 空密码自动登录、首次登录 `select volume C` + `extend filesystem` 自动扩 C:、14 项驱动安装并重启一次的脚本。C: 是卷级扩展（不依赖盘符磁盘序号），扩展目标就是 `windows` 分区边界（150.21 GiB） |
| `boot_a_resign.img` | ❌ **禁止用于 `boot_a`** | 这是 WoA 的 U-Boot，双系统 `boot_a` 必须是原厂 519 安卓内核的 testkey 重签版 |
| `vbmeta_a_full.img` / `vbmeta_a_woa_merged.img` | ❌ 不要直接刷 | `vbmeta_a_full.img` 是 12-17 旧态，对不上后来 `init_boot`/`odm`；`vbmeta_a_woa_merged.img` 是按当时（含 init_boot debug `79d530cc` / odm `66d77c39`）合并的，只适合当时的 WoA 组合。双系统请按本机 12-17 备份的 `vbmeta_a.bin` 现场重新构建 |
| `metadata.bin`（备份中） | ⚠️ 建议清零而非恢复 | 旧 `metadata` 记录了旧 `userdata` 加密密钥状态，而 `userdata` 已缩容清空；按 12-23 验证过的全量恢复经验：清 `metadata` 全 64 MiB + `userdata` 前 64 MiB，让安卓首启自行格式化加密 |

---

## 四、UniXNU UEFI 启动项配置要点

### 4.1 先搞清楚 UniXNU UEFI 里的“两层菜单/配置”与原版限制

阅读 `limingerf/unixnu-tb710uefi` 源码可确认，实际启动顺序是：

1. `DeviceBootManagerLib`（`DeviceBootManagerAfterConsole`）**先运行 FV 内的 `Tb710fuMenu`（中文卡片菜单）**，`BdsEntry` 还没正常走；
2. `Tb710fuMenu` 的配置来自 `Tb710fuMenuConfig.c`：遍历内部非可移动 `SimpleFileSystem` 卷，找 **第一份**能打开的 `\EFI\UniXNU\unixnu.toml`（只解析 `[boot] timeout/default` 和 `[[entry]] id/title/type/action/path/enabled`）；
3. **`Tb710fuMenu` 的三个原版硬限制（必须知道）**：
   - `MapAction()` 把 `type="efi"` / `"xnu"` / `"linux"` 或 `action="boot"` / `"exit"` 全部映射为 `TB710FU_ACTION_BOOT`，而 `ExecuteAction(ACTION_BOOT)` 只是**退出菜单返回 BDS**（`path` 只被当作副标题字符串显示，**从不执行 `LoadImage`**）！
   - 退出 `Tb710fuMenu` 后，BDS 会继续运行 FV 里的 **`UniXNU` 启动管理器应用**（来自 `UniXNU/UniXNU` 的 `UniXNUPkg/Application/UniXNU`）。**UniXNU 自己的启动管理器才是真正支持 `type="efi"` + `path` 做 `LoadImage`/`StartImage` 的**（`Boot.c` 第 181 行 `gBS->LoadImage`；`Config.c` 第 1165 行 `Entry->Path = MakePath(L"\EFI\UniXNU", Path)`，即 `path` 相对于配置文件所在卷的 `\EFI\UniXNU\`，也支持 `fv:<GUID>` 从固件卷加载）。
   - **`Tb710fuUfsDxe` 只探测 LUN4 和 LUN0，而且安装 BlockIo 时用的协议 GUID 是自定义的 `gTb710fuUfsLun4ProtocolGuid` / `gTb710fuUfsLun0ProtocolGuid`（`8E3A5C14-…`），不是标准 `gEfiBlockIoProtocolGuid`**（源码注释明确说“避免 PartitionDxe/FatDxe 扫描全部安卓分区”）。所以尽管 `DXE.inc` 里已经包含了 `PartitionDxe` 和 `Fat.inf`，**原版的 UFS LUN0 上的 FAT 分区（包括 `w_esp`）不会自动变成 `SimpleFileSystem` 卷**，`unixnu.toml` 放在 `w_esp` 上原版读不到，`type="efi"` 也加载不到它。

### 4.2 因此必须做的最小固件改动（4 个要点）

1. **新增 `WoaEspBridgeDxe`（标准 BlockIo 桥接 DXE 驱动）**
   - 用 `LocateHandleBuffer(ByProtocol, &gTb710fuUfsLun0ProtocolGuid, …)` 找到 UniXNU 已就绪的 LUN0 句柄，取出其 `EFI_BLOCK_IO_PROTOCOL*`（结构体就是标准布局，可直接读 `Media`/`ReadBlocks`/`WriteBlocks`）。
   - 在**一个新的 handle**上安装标准 `gEfiBlockIoProtocolGuid`（包装 LUN0 的 `ReadBlocks`/`WriteBlocks`/`Reset`/`FlushBlocks`，`Media` 复制后设独立 `MediaId`、`LogicalPartition=FALSE`、`IoAlign=4`）+ 一个合法且不冲突的 `EFI_DEVICE_PATH_PROTOCOL`（例如 `VendorDevicePath` 用自定义 GUID 或 `MessagingDevicePath` 的 `MSG_SCSI_DP`，避免与原 handle 的 DevicePath 冲突导致 `ConnectController` 异常）。
   - 接着调用 `EfiBootManagerConnectAll()` 或直接 `gBS->ConnectController(NewHandle, NULL, NULL, TRUE)`，让已有的 `DiskIoDxe → PartitionDxe` 枚举 LUN0 GPT 并发布各分区 BlockIo、`Fat.inf` 挂载 `w_esp` FAT32。
   - 把该驱动加进 `Platform/Lenovo/tb710fuPkg/tb710fu.dsc`、`Include/DXE.inc`（放在 `Tb710fuUfsDxe` 之后、`BdsDxe` 之前，或同时在 `Include/APRIORI.inc` 里排在 `PartitionDxe` 之前/之后均可——只要它在 BDS 跑起来前完成 `ConnectController`）。
   - 安全性：保持 `super`（非 FAT）不会被误挂，`w_esp` 变成标准 FAT `SimpleFileSystem` 后，`Tb710fuMenuConfig` 与 `UniXNU` `Config.c` 都能读到 `w_esp` 上的 `\EFI\UniXNU\unixnu.toml`。由于 `vendor_boot_b` 保持原厂安卓镜像且 `boot_b` 的 `ramdisk_size=0`，`UniXNURamDiskDxe` 在找不到 `"UNXNFAT1"` mailbox 且 `/chosen` 无 `linux,initrd-*` 时会直接 `return`（源码已核实优雅退出），不会生成竞争的 ramdisk FAT 卷，**保证 `w_esp` 成为唯一配置来源**。

2. **让 Windows 项真正可执行：推荐“统一走 `woa_boot.efi`”**
   - 在 `w_esp` 上放一个小型 **PE32+ EFI 应用** `\EFI\UniXNU\woa_boot.efi`（用 EDK2 编译成标准 `.efi` 放入 FAT；它负责：① 调 UEFI BlockIo 做 `WoaPrep` GPT/BCD 修补；② 从同卷读 `\EFI\WOA\mu-p1-win11.bin` 到 `0x980100000`；③ `win11_clear`；④ `ExitBootServices` 后按 BootShim 约定跳转）。
   - 这样它既能被 **UniXNU 自带启动管理器**（`type="efi"`, `path`）直接 `LoadImage/StartImage`（零改动 `UniXNU` 框架源码），也能在需要时从 `Tb710fuMenu` 调用。

3. **改造 `Tb710fuMenu` 使中文卡片菜单也能直接选 Windows（推荐，体验最好）**
   - 在 `Tb710fuMenuConfig.h` 增加动作 `TB710FU_ACTION_WINDOWS`；在 `Tb710fuMenuConfig.c` 的 `MapAction`（或 entry 解析处）**优先对 `id="windows"` 特判返回 `TB710FU_ACTION_WINDOWS`**（保留 `action` 字段为空，以兼容 `UniXNU` 的 `Config.c`）。
   - 在 `Tb710fuMenu.c` 的 `ExecuteAction` 增加 `case ACTION_WINDOWS`：遍历 `SimpleFileSystem` 卷找到存在 `\EFI\UniXNU\woa_boot.efi` 的那个卷（**不要盲用第一个卷**，避免命中其他 FAT 卷），用 `FileDevicePath(Volume, L"\\EFI\\UniXNU\\woa_boot.efi")` 调 `gBS->LoadImage(FALSE, gImageHandle, Dp, NULL, 0, &Img)` → `CleanupGraphics()` → `gBS->StartImage(Img, NULL, NULL)`。若返回失败则提示并留在菜单（`TimeoutMs` 清零，不反复死循环）。
   - 在 `SerialHandleCommand` 里可选增加 CDC 串口命令 `windows`（映射到 `ACTION_WINDOWS`），这样 PC 脚本除了发 `android` 也能发 `windows`（类似 `scripts/uefi_catch_android.py` 改个关键字即可）。
   - 字库注意：`gen_chinese_font.py` 只收录源码里出现过的字符，`Title` 若写**中文**但字库里没有对应字形会显示方框/缺字；**配置里自定义项的 `title` 建议用纯 ASCII 英文**（如 `"Windows 11"`、`"Android 16"`），或重跑 `gen_chinese_font.py` 更新 `Tb710fuFont.h`。纯 ASCII `title` 会被原样显示；非 ASCII `title` 会回退到内置动作标题。

4. **`timeout` 与 Windows 首启自动重启的配合**
   - 原版 `Tb710fuMenu` 对 `ACTION_BOOT` 的超时处理是直接 `return EFI_SUCCESS`（退出菜单给 BDS）；对我们新增的 `ACTION_WINDOWS` 超时处理要照抄 `ExecuteAction` 成功返回后的分支（执行完不要留在菜单空转——`StartImage` 成功的话不会返回；若返回说明失败，设 `TimeoutMs=0` 停止自动重试）。
   - `[boot] timeout` 建议设 **5~8（单位已核实为秒）**：`Tb710fuMenu.c` 的 `UefiMain` 中 `Sec = (Config->Timeout > 0) ? Config->Timeout : 默认秒数`，随后 `TimeoutMs = Sec * 1000U`，循环用 `ElapsedMs` 累加 10ms 与 `TimeoutMs` 比较。`timeout = 0` 会让菜单默认隐藏不显示（见 `MENU_CONFIG.md`），本方案**不要设 `timeout = 0`**（设正数秒数；按住音量键强制唤出菜单的逻辑保留）。

### 4.3 推荐的 `w_esp` 上 `\EFI\UniXNU\unixnu.toml`（双兼容模板）

**关键原则：只写 100% 合法的 `UniXNU` 语法，不要写 `action="windows"` / `"android"` / `"edl"`。**
原因：`UniXNU` `Config.c` 对 `type="action"` 只认 `reset|shutdown|exit|tools`，遇到其它 `action` 会调 `ConfigError`（记入 `Config->Error` 并打日志）。因此 `unixnu.toml` 中 Windows 项用 `type="efi"` 且不写 `action`；「启动安卓 / EDL / Fastboot / 切槽修复」直接由 `Tb710fuMenu` 的内置卡片项提供（不依赖配置文件里的非法 `action`）。

```toml
version = 1

[boot]
timeout = 8            # 单位：秒（UefiMain 里 TimeoutMs = Sec * 1000U）；切勿写 0（0 默认隐藏菜单）
default = "windows"    # 超时默认项：Tb710fuMenu 的 ResolveConfiguredDefault 按 Items[].Id 命中；UniXNU 亦按 id 匹配

[[entry]]
id = "windows"
title = "Windows 11"   # ASCII 标题，保证内置字库可显示；subtitle 显示 path
type = "efi"           # 对 UniXNU 全量管理器：Boot.c 拼 \EFI\UniXNU\woa_boot.efi 后 LoadImage/StartImage
path = "woa_boot.efi"  # 省略 action 字段，两个解析器都不报错
enabled = true
```

配套的两处代码映射（一次改好，配置保持干净）：
- 在 `Tb710fuMenuConfig.c` 的 `MapAction`（或解析 entry 处）**优先判断 `id == "windows"`** → 返回 `TB710FU_ACTION_WINDOWS`（`type="efi"` 不再只映射成 `ACTION_BOOT`）。
- 确认 `ResolveConfiguredDefault`（源码已核实存在）的行为：它先匹配硬编码 `"android"/"permanent"` 等 ID，然后循环 `mMenuConfig.Items[]` 匹配 `DefaultId` 并返回 `Items[Idx].Action`。只要上一步把 `id="windows"` 项的 `Action` 设为 `TB710FU_ACTION_WINDOWS`，`default = "windows"` 就会经循环分支准确返回 `ACTION_WINDOWS`，超时与手动确认都走 Windows。
- 安卓/维护入口：`Tb710fuMenu` 自带的默认卡片（`id="android"` → `DoSlotSwitch()` 切 `_a`+LUN1+清 BCB+复位、`id="edl"` → `BootToEdl()`、`fastboot`/`resetslot` 等）由代码内置保留，**不写进 `unixnu.toml`**。这样同一份配置在 `Tb710fuMenu` 与 `UniXNU` 全量管理器里都是零 `ConfigError`。

### 4.4 菜单倒计时、CDC 串口与切槽底层要点

- **CDC 串口**：`VID=0x1209, PID=0x0001`，序列号/`HWID` 含 **`TB710FUUEFI001`**，波特率 115200。原版支持命令：`help / ?`、`boot`、`android`、`fastbootd`、`fastboot`/`bootloader`、`recovery`、`edl`/`9008`、`diag`、`slot`、`resetslot`、`reboot`、`shutdown`。发 `android\n` 会触发 `DoSlotSwitch()`，PC 侧 `scripts/uefi_catch_android.py` 已封装好“等端口 → 发 `android` → 看返回含 `switching`/`Android`”的流程。
- **切槽属性与 UFS LUN**：`Tb710fuSlotSetActive` 会写 LUN4 的 GPT 属性并重算主备 CRC：boot 对目标槽 `0x3F`、另一槽 `0x3A`，其它 `_a/_b` 对为 `0x04`/`0x00`；必要时交换 `QcomInactiveGuid`（`PartitionTypeGUID`）；然后调用 `gTb710fuUfsBootLunProtocolGuid` 把 `bBootLunEn` 设为 `1`（A）或 `2`（B），最后菜单代码清 `misc` BCB 并 `ResetSystem(EfiResetCold)`。
- **不要混用 `Tb710fuBootSlotLib.h` 注释与实现**：头文件注释还写着“只改 bit0”，但 `.c` 实现已升级为 Qualcomm 全套（`0x3F/0x3A/0x04/0x00` + TypeGUID + `bBootLunEn`），**以 `.c` 为准**。
- **`BOOT_TARGETS.md` 与代码版本差异**：该文档写的 `TZ_FORCE_DLOAD` SCM 方案和 `recovery` 尚未实机验证；README 则注明“菜单触控与串口 `edl` 命令均已实测直进 9008”（当前 `Tb710fuMenu.c` 的 `BootToEdl` 用的是直接 SMC 读写 TCSR `0x01FD9000` bit 0 的内联实现）。以当前源码为准，且首次装机后优先验证一次「菜单 `edl` → 电脑识别 9008」作为救砖兜底。

---

## 五、需要参考或调整的关键仓库文件

### 5.1 本地工作区与 `TB710FU-WOA-unlockfree`（解锁/签名与 EDL 工具链）

| 文件 | 作用 | 复用 / 调整要求 |
|---|---|---|
| `D:\shuaji\TB710FU-WOA-unlockfree\woa_unlockfree.py`（本地版比 GitHub 版新） | 免解锁构建与 9008 刷写 | **本地版多出 `_reshape_userdata_full()`（2026-12-20 更新），GitHub main 版还没有**（远端 `README.md` 也没有 12-20 的 233.9 GiB 段落）。复用它的：`cmd_check`（testkey/ABL 公钥/回滚索引检查）、`cmd_build` 第 3 步 CN279 ABL 补零、第 4 步 `vbmeta` 全描述符换 boot 链公钥 + testkey 签、第 5 步 `add_hash_footer`（注意 `--rollback_index_location 3`）、`cmd_enter`（9008 进入，含 fresh Sahara `chip_serial` 校验）、`edl ws` 写入 + 读回 sha256 比对。 |
| 同上：`cmd_flash` 与 `_reshape_userdata_full` | GPT reshape 参考 | **不要直接调用它的 `flash` 主流程或原样照搬 `_reshape_userdata_full`**：它会删掉 `metadata` 并把 `super` 改成 ESP、`userdata` 扩到盘尾——与双系统目标相反。只参考它的“读 LBA→改 `bytearray`→`zlib.crc32` 重算 entries CRC 与 header CRC（先清零 header+16 字段）→写文件→`edl ws`→读回逐字节比对”套路，并**同时写备份 GPT**（本地 `_reshape_userdata_full` 的备份段用 `bbase = alt - 2` 硬编码偏移，建议改成读 `bh+72` 的 `PartitionEntryLba` 和 `AlternateLBA` 精确定位，不要硬编码）。 |
| `woa_unlockfree.py` 的 `_fix_gpt_unbootable` | 修槽位 unbootable 卡死 | 可参考（按槽参数化：原版只扫 `_a`，本方案 Windows/UEFI 在 `_b` 活动时要能清 `_b` 的 unbootable）。另注意 `README-恢复说明.md` 踩坑：真机验证过的 `boot_a` byte54 值有 `0x77`（successful=1 等），而 `_fix_gpt_unbootable` 写的是 `0x74`；若 ABL 报 `slot-unbootable:a=yes` 且排障，先清 `metadata`/BCB 并按已验证值处理。 |
| `TB710FU-WOA-unlockfree\assets\avbtool.py`、`testkey_rsa4096.pem/.bin` | AVB 工具与测试密钥 | 直接复用（testkey 公钥 bin 1032 B，SHA1 校验见 `woa_unlockfree.py` 常量）。签名需本机 `openssl.exe` 在 PATH。 |
| `D:\shuaji\README-文件说明.md` / `README-恢复说明.md` | 现场说明 | 以 `README-文件说明.md` 为准（旧恢复说明里的 `_drivers`、原包 zip、`_tools\woa-src` 已删）。 |
| `_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\` | flashkit 运行时（`runtime\windows-x64\python\python.exe` 带 `edlclient`，`kit\app.py`，`tools\tb\sources.py` `EdlSource`、`layout.py` `parse_printgpt`/`ab_state`/`active_slot`、`flash.py` `Writer`） | 复用 `EdlSource` / `src.edl('ws', lba, file, '--lun=0')` / `src.read_sectors` / `src.edl('setbootablestoragedrive', '1'或'2')` / `src.edl('printgpt', ok=r'Parsing Lun 0')` / `src.reset()`。下载的 `dualboot` 脚本里 `KIT` 已指向 `D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64`（无需改），真正失效的是 `sys.path.insert(0, r'D:\shuaji\_tools'); import mac_adapt_flash as maf`（文件已删）和 `MACROOT = D:\shuaji\mac-iso\adapt`。 |
| 备份 `work\backup\YOUR_DEVICE_SERIAL-20261217-144319\` | 原厂 519 全量备份（22.26 GB，`complete: true`） | 回退与提取 `super.bin`、`boot_a.bin`、`vbmeta_a/b.bin`、`gpt_main0.bin` 等唯一来源。**动手前再复制一份到其它磁盘/目录**；恢复它对应的全量流程见 `README-文件说明.md` 第 66 行（自带 `tb710fu.py restore` 只写当前槽启动链+super 且要求 GPT 一致，不能用来跨改 GPT 后恢复，需全量写 6 个 LUN GPT + 104 分区 + 清 metadata/userdata 头）。 |

### 5.2 `deinthoedoka/TB710FU-WOA`（WoA 引导链与 Windows 首启）

| 文件 | 问题点 | 需要的调整 |
|---|---|---|
| `bootloader/uboot/overlay/cmd/woa_prep.c` | ① `patch_gpt_types` 把 `super` 硬改成 ESP type GUID、`userdata` 硬改成 Basic Data，并把 `super`/`userdata` 的 UniqueGUID 当 BCD 的 esp/win GUID；② `mark_ab_slot_successful` 硬编码扫 `_a` 且只刷主 GPT 后同步备 GPT；③ `patch_bcd_file` 用 U-Boot `fs_set_blk_dev("scsi", "%d:%x", devnum, super_part)` 在名为 `super` 的分区挂 FAT | **若保留 U-Boot 做 Windows 启动桥（方案 B）必须改**：新增 GPT 分区名常量 `w_esp`（用于 ESP type GUID、BCD `esp` GUID、挂载 FAT 找 BCD 与 `mu-p1-win11.bin`）和 `windows`（用于 Basic Data type GUID、BCD `win` GUID）；**绝不修改 `super` 和 `userdata` 的 TypeGUID**（保留 `proinfo` 误标 ESP 时的自愈修复 `1dfd76d9-…` 逻辑）；`mark_ab_slot_successful` 改为对当前 UEFI 活动槽 `_b`（或按 `boot_b` byte54 的 active/priority 位判断）刷新 `successful(0x40)`/`tries(0x30)`/清 `unbootable(0x80)`，不要误切活动槽。若走纯 UEFI `WoaPrep`（方案 A 推荐），把这些逻辑用 UEFI `BlockIo` + `SimpleFileSystem` API 在 C 里重写（函数仅约 200 行，CRC 用 EDK2 自带 `CalculateCrc32` 或 zlib crc32 等价实现——注意 EDK2 `CalculateCrc32` 就是标准 CRC-32/ISO-HDLC）。 |
| `bootloader/uboot/overlay/board/qualcomm/tb710fu.env` | `boot_win11` 循环找名为 `super` 的分区并 `fatload ... /EFI/WOA/mu-p1-win11.bin`；`win11_clear` 清 `0x980008000` 等地址；`booti 0x980100000 - ${fdtcontroladdr}` | 若用 U-Boot 桥：把 `part number scsi ${bootdev} super superpart` 改成 `w_esp`（只扫 LUN0 对应 scsi 设备，避免误扫别的盘）。`win11_clear` 的 5 组内存地址和 `0x980100000` 加载地址必须保留。 |
| `packaging/woa-pack/pack_uefi_bootimg.py` | 把 BootShim+FD 打成 v4 `ANDROID!` boot.img（`ramdisk_size=0`）并 testkey 签 footer | 参考它打包 UEFI（注意它默认检查 `ARMd` 头，而 UniXNU `SILICIUM_UEFI.fd` 是裸 FD（偏移 40 为 `_FVH`）——**裸 FD 直接做 kernel 时不要断言 `ARMd`**，或用 UEFI 源码 `pack`/`boot.img` 构建产物：确认最终 `boot_b` 满足 `Tb710fuSlotDetectUefiSlot` 的判定：`kernel_size < 4MiB` 且 `ramdisk_size == 0`（裸 FD 3 MiB 直接满足）或偏移 40 裸 `_FVH`）。另外它 `add_hash_footer` 没传 `--rollback_index_location`，**我们要显式加 `--rollback_index_location 3` 和 `--rollback_index 1736035200`**，并用与 `vbmeta` 中 `boot` 链 descriptor 匹配的 salt。 |
| `bootloader/uboot/scripts/pack_uboot_bootimg.py` | U-Boot 打包 v4 boot_a.img | 仅参考 v4 header 结构（page=4096、`hdr[44:44+1536]` 清零 cmdline 等），不要在 `boot_a` 上用 U-Boot。 |
| `packaging/woa-pack/build_direct_release.py` | Windows 首启脚本（第 180–183 行） | 首启用 `select volume C` + `extend filesystem`（卷级，不挑磁盘号/分区名），对我们独立的 `windows` 分区完全兼容；确认 `BCD` 保留 `testsigning`/`nointegritychecks` 开启。 |
| `bootloader/mu-silicium/README.md` 与 `overlay/Resources/Configs/tb710fu.toml` | WoA Mu UEFI 编译基线（Mu-Silicium `30cadfb43a8c` 等）与 FD 配置（`base=0xA7100000`, `size=0x400000`） | 直接使用 WoA 已编好的 `mu-p1-win11.bin`（即本地 `super_esp.raw` 里的那份 4,194,416 B），**不要自己换 macOS 的 UniXNU Mu 去引导 Windows**。 |

### 5.3 `limingerf/unixnu-tb710uefi` 与 `UniXNU/UniXNU`（UniXNU UEFI 本体）

| 仓库文件 | 参考 / 调整点 |
|---|---|
| `Platform/Lenovo/tb710fuPkg/Library/DeviceBootManagerLib/DeviceBootManagerLib.c` | 确认 `Tb710fuMenu` 在 `AfterConsole` 先启动，且 `StartImage` 返回后才继续 BDS。我们的 `ACTION_WINDOWS` 在 `StartImage(woa_boot.efi)` 成功后不会返回；若返回则当失败处理并回菜单。 |
| `Platform/Lenovo/tb710fuPkg/Applications/Tb710fuMenu/Tb710fuMenu.c` | 改 `ExecuteAction` 新增 `case ACTION_WINDOWS` 分支（`ResolveWindowsEfiPath` 遍历 `SimpleFileSystem` 找存在 `\EFI\UniXNU\woa_boot.efi` 的卷）、超时分支处理（约第 1798 行）、CDC 串口命令表（可选加 `windows`）。默认项函数名已核实为 **`ResolveConfiguredDefault`**：先匹配硬编码 `"android"/"permanent"` 等 ID，再循环 `mMenuConfig.Items[]` 匹配 `DefaultId` 并返回 `Items[Idx].Action`——所以无需改该函数，只要 `MapAction` 把 `id="windows"` 的 `Items[].Action` 设为 `ACTION_WINDOWS`，`default="windows"` 即可命中。 |
| `Platform/Lenovo/tb710fuPkg/Applications/Tb710fuMenu/Tb710fuMenuConfig.c` / `.h` | 按 4.3 的策略：建议 `id="windows"` 在 `MapAction` 里优先映射为新 `TB710FU_ACTION_WINDOWS`；配置 `path` 若显示副标题，ASCII 路径最长 127 B 会拷进 `Item->Sub`（`CHAR16 Sub[96]`，注意截断——源码 `CopyAscii` 有边界保护）。配置文件搜索跳过 `RemovableMedia=TRUE` 的卷（我们的 UFS LUN0 `RemovableMedia` 被 `Tb710fuUfsDxe` 设为 `FALSE`，通过）。 |
| `Platform/Lenovo/tb710fuPkg/Drivers/Tb710fuUfsDxe/Tb710fuUfsDxe.c` | **不要破坏它现有的自定义协议安装**（`Tb710fuSlotDxe`/`BootSlotLib`/`WriteBcb` 依赖 `gTb710fuUfsLun0ProtocolGuid` / `gTb710fuUfsLun4ProtocolGuid` 和 `gTb710fuUfsBootLunProtocolGuid`）。推荐另建 `WoaEspBridgeDxe` 独立桥接，而不是直接改它的 `InstallMultipleProtocolInterfaces` 字符串 GUID。若担心 LUN0 上其它分区暴露给 `bootmgfw.efi` 影响启动项枚举，可在桥接驱动的 `BlockIo` 层**只放行读、或对 `windows` 分区单独做分区级 BlockIo 过滤**（最小方案直接整 LUN0 桥接即可，`PartitionDxe` 自己按 GPT 过滤）。 |
| `Platform/Lenovo/tb710fuPkg/Library/Tb710fuBootSlotLib/Tb710fuBootSlotLib.c` | 切槽实现：`Tb710fuSlotDetectUefiSlot`（识别 `boot_a/b` 内容来判定 UEFI 槽在哪个槽，进而算 Android 槽）与 `Tb710fuSlotSetActive`（GPT 属性/TypeGUID/LUN）。**确认 `boot_a` 不能被误判为 UEFI**：`boot_a` 是原厂安卓内核（`kernel_size` 通常 >15 MiB，不满足 `<4 MiB`），不会误判；`boot_b` 的 UEFI v4 镜像 `kernel_size` 必须 `< 4 MiB`（3 MiB FD 满足）且 `ramdisk_size == 0`，否则「启动安卓」会因 `Found==0` 报“无法判定固件槽”。 |
| `Platform/Lenovo/tb710fuPkg/Library/MemoryMapLib/MemoryMapLib.c` | 核实 Mu 加载地址 `0x980100000` 落在 `RAM_Low0`（`0x84A00000..0x9B000000`，`Conv` 常规内存）内；而 WoA Mu 的目标 `FD_BASE=0xA7100000`（4 MiB 到 `0xA7500000`）**正好覆盖 UniXNU UEFI 自己的 `UEFI_FD` 与 `UEFI_FD_Reserved`（`0xA7100000..0xA7600000`）**。因此**必须 `ExitBootServices` 后再跳 BootShim**，且跳转执行代码本身必须在 `0x980100000` 这段不会被覆盖的区域（BootShim 本来就是设计成在加载地址原地运行、把 `_Payload` 拷到 `FD_BASE`，满足这一点）。 |
| `Platform/Lenovo/tb710fuPkg/Include/DXE.inc`、`tb710fu.dsc`、`tb710fu.fdf`、`Include/APRIORI.inc` | 加入 `WoaEspBridgeDxe.inf`；`DXE.inc` 已有 `PartitionDxe`、`Fat.inf`、`DiskIoDxe`、`EnglishDxe` 和 `BdsDxe`，不用额外补 FAT 驱动。若用 FV 内嵌 `woa_boot.efi` 作为兜底，加进 `tb710fu.fdf`（同时 `woa_boot.efi` 也放一份在 `w_esp` 便于更新）。 |
| `UniXNU/UniXNU` `package/UniXNUPkg/Application/UniXNU/`（`Config.c`、`Boot.c`、`Volume.c`、`Main.c`）与 `UniXNURamDiskDxe.c` | 参考 `UniXNUResolveImagePath`（支持 `fv:` 和相对 `\EFI\UniXNU\` 的 `FileDevicePath`）与 `Boot.c` 用 `gFdtTableGuid` 从 System Configuration Table 获取 FDT 指针的写法（我们跳 BootShim 时 `x0` 传 FDT 指针正好可用 `EfiGetSystemConfigurationTable(&gFdtTableGuid, &Fdt)` 取得；若 WoA Mu 对 FDT 内容挑剔，改用从 U-Boot `${fdtcontroladdr}` 提取的设备树——见风险表）。`UniXNURamDiskDxe` 在无 ramdisk 时安全返回 `EFI_SUCCESS`。 |
| 构建方式 | `limingerf/unixnu-tb710uefi` 基于 **Project-Silicium/Mu-Silicium**（CLANGPDB / AARCH64 / DEBUG，`LLVM 17`），`Scripts/build.sh` 通过 `MU_ROOT` 软链 `tb710fuPkg` 编译，参数含 `FD_BASE=0xA7100000`、`FD_SIZE=0x300000`（3 MiB）。产物 `Artifacts/SILICIUM_UEFI.fd`（当前提交版 3,145,728 B，SHA256 `01ad1f81…`；自己改代码重编后哈希会变，属正常）。注意 `UniXNU/UniXNU` 依赖 `UniXNU/uefi-sheng`（pin commit `66421cb7…`）作为 Mu 基座时，需要按其 `build_uefi` 包环境或让 `tb710fuPkg` 包含 `UniXNUPkg` 源路径（`board.toml` 的 `packages` 列表给了包含关系参考）。 |

### 5.4 `ZHUYAOXI/tb710fu-dualboot`（A/B 槽驻留、EDL 救援脚本）

| 文件 | 参考 / 调整点 |
|---|---|
| `scripts/switch_to_b_now.py` / `scripts/switch_to_a.py` | 作为 EDL 手动切槽与救援参考：改 LUN4 主备 GPT byte 54（`0x3A/0x7F` 或 `0x00/0x04`）、按需交换 `QCOM_INACTIVE` TypeGUID、`setbootablestoragedrive 2` 或 `1`、清零 `misc`、reset。**文档/脚本注释存在历史漂移**：`switch_to_a.py` 的 docstring 还写着“Switch active slot back to A (UEFI menu)”（名字互换前的旧注释），而 `docs/02-dualboot.md` 互换后 `A` 是 Android。本方案 Android=`_a`、UEFI=`_b`，所以**去安卓用 `switch_to_a.py` 的槽位方向（A active + LUN1），去 UEFI/Windows 用 `switch_to_b_now.py`（B active + LUN2）**，运行前务必人工核对打印出的 `active` 与 `boot_a`/`boot_b` flags，不要信旧注释。另外这两个脚本 `import mac_adapt_flash as maf`（来自已被删除的 `D:\shuaji\_tools\mac_adapt_flash.py`）且写死了 `KIT`、`TMP`、`MACROOT` 路径，复用前要把 `hdr_info/store_ents/names_of/write_blob/QCOM_INACTIVE` 这几个小工具函数自带进新脚本，并把 `KIT` 改为 `D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64`。**`mac_adapt_flash.py` 本地已随清理删除，不能假设它还在。** |
| `scripts/swap_slot_names.py` | 仅作 GPT 名字互换原理参考，**本方案不要执行**（它还会把 `total0` 硬编码为 61390848、要求执行后 `active_slot == '_a'`）。 |
| `scripts/recover_lun4_gpt.py`、`scripts/kit_action.py` | 救援参考：从备份基线恢复 LUN4 前后 GPT（`before_flash_lun4_front.bin`/`back.bin` 若本地无快照，用本机备份目录的 `gpt_main4.bin`/`gpt_backup4.bin` 制作 LBA 0 与末尾 34 扇区恢复镜像——注意 `gpt_main4.bin` 文件大小是 139,264 B（34×4096）还是纯 33 扇区数据需先核对字节数再写）。`kit_action.py` 用于判定设备当前是 9008 / android / fastboot。 |
| `scripts/uefi_catch_android.py` | 直接用 pyserial 连 `TB710FUUEFI001` 发 `android\n`（脚本已验证）。需 Python 环境装 `pyserial`（kit 自带 python 若无则 `python -m pip install pyserial`，或用系统 Python）。 |
| `scripts/autoslot.rc`、`autoslot.sh`、`autoslot_watch.sh`、`ksu_stage.sh` 与 `docs/03-autoslot.md`、`docs/04-timerroot-kernelsu.md`、`docs/05-attempts.md` | **无 root 自动驻留方案的核心参考**（见第六节状态机）：`autoslot.sh` 在 `boot_completed` 后 `sleep 10` → 后台跑 `autoslot_watch.sh` + 前台 `KEEP_STAGE=1 timer --conf timer.conf fake`；watcher 轮询 `su` 成功后调 `service call android.hardware.boot.IBootControl/default 1`（查当前槽）→ `service call … 9 i32 1`（切 B=1）→ 杀 timer、清 `rootd.sock`、`ksud feature set su_compat 0` → 确认 `su` 消失且 `getenforce` 为 `Enforcing`。Android 在 `_a`、UEFI 在 `_b`，`i32 1` 参数**正好不用改**。`ksu_stage.sh` 里历史的 `rmmod kernelsu` 会导致 kernel panic，**严禁使用 `rmmod` 或 `ksud unload`**，只用 `su_compat 0`。`autoslot.rc` 必须带全 `group … readproc uhid readtracefs`（否则 TimerRoot 读不到 `trace_pipe_raw` 报 `page event ids not found`），`seclabel u:r:shell:s0`。 |
| `scripts/flash_autoslot.py`、`scripts/build_autoslot_vbmeta.py`、`artifacts/` | 提醒：`artifacts/README.md` 里的 `vbmeta_a 479082`、`init_boot_a 674870` 等 LBA 是旧现场**互换分区名之后**的值，脚本必须用 `src.parts[name]['start']` 动态取值，绝不能抄死。**不建议直接刷 `artifacts` 成品镜像**（它们绑定旧现场的 `init_boot_debug.img` 摘要 `79d530cc…` 与固定 odm 三段 extent，且 `init_boot_debug` 的 `ro.debuggable=1` hack 作者自己注明“实测不起作用”）。若要驻留功能，正确做法是：**保留原厂 `init_boot_a` 不动**（这样 `vbmeta_a` 里 `init_boot` 的原厂 hash descriptor 完全不用改）；只基于 12-17 备份里原厂的 `odm` 逻辑分区做 ext4 修改（删 `/etc/NOTICE.xml.gz` 腾空间、加 `/etc/init/autoslot.rc`，inode/xattr 标签保持 `vendor_file` 不要改根目录 label，否则 `ueventd` 读不到 `ueventd.rc` 会把块设备 label 掉回 `block_device`）→ `avbtool add_hashtree_footer` 用原 salt、`--do_not_generate_fec`、`partition_size=1585152` 重算 hashtree → 在 `vbmeta_a` 里只替换 `odm` 的 hashtree descriptor（boot 链换 testkey，testkey 签整表）→ 先写 `odm` 的 3 个 extent（extent 的 `target_offset` 用脚本从 **当前 stock `super` 镜像的 lp 元数据**读取确认，不要盲抄 `flash_autoslot.py` 里硬编码的 `[(3032,2048),(48,29616304),(16,34380960)]`，虽然同一原厂 `super` 理论上一致但应验证）→ **最后写 `vbmeta_a`**（顺序：先内容后 vbmeta）。 |
| 第三方运行文件（仓库不分发，需自行下载） | TimerRoot-Next（`https://github.com/laobinggunzhao-lab/TimerRoot-Next`，取 `timer` 二进制 334,144 B，并用其 `tools/derive/cve98260_auto.py` 对**我们最终要刷的原厂 `boot_a.bin`** 跑出 `timer.conf`——`timer.conf` 与内核精确绑定，仓库里的 `artifacts/timer.conf` 基于原厂 `boot_a` 推导，若 `boot_a` 内容不变理论上一致，但仍建议对本机 `boot_a.bin` 重新校验/生成）；KernelSU v3.3.2 APK 里的 `lib/arm64-v8a/libksud.so` 改名 `ksud`（约 5.4 MB）。均放 `/data/local/tmp/` 并 `chmod 755`（注意：首次写 `userdata` 后 Android 首启会清空/格式化 `/data`，这些文件要在 **Android 首次正常进桌面之后**再通过 adb push 进去）。 |
| 备选：Magisk/KSU 常驻 root 模块（`limingerf/unixnu-tb710uefi` 的 `Android/ksu-module/service.sh`） | 若用户本来就愿意常驻 KernelSU/Magisk，这个脚本更简单：开机完成后 `sleep 20`，根据 `ro.boot.slot_suffix` 自动算目标槽（`_a`→切 1，`_b`→切 0），并校验 `boot` 分区里确有 `_FVH` / `tb710fu-unixnu` 标记才切，防呆开关 `/data/adb/unixnu_dualboot/disabled`。缺点是需要改 `init_boot_a`（Magisk/KSU 修补）并在 `vbmeta_a` 更新 `init_boot` hash descriptor 重签，且常驻 root 有副作用。 |

---

## 六、实施顺序（建议分阶段、可回退）

1. **准备与备份（绝不可省）**
   - PC 留 ≥ 80 GB 空余（当前 D: 清理后约 132 GB 空闲，够用；不用再拉 28 GiB 全量 sparse 以外的巨型临时文件）。
   - 把现有 `work\backup\YOUR_DEVICE_SERIAL-20261217-144319\` 整体拷一份到移动硬盘/其它目录。
   - 正常开机状态下重新做一次 **9008 全量备份（或至少 6 个 LUN 的 `gpt_main*`/`gpt_backup*` + `persist/misc/proinfo` 校验读回）**，确认 `chip_serial = YOUR_DEVICE_SERIAL`、电量 ≥ 50%、USB 直连主板口。记录当前 519 的 `init_boot` / `odm` 状态（避免拿 12-17 后发生变化的描述符去拼旧 vbmeta）。
2. **离线生成全部镜像（不连平板也能先做）**
   - `abl`：`abl_a_cn279.img`（同一份写 `abl_a`/`abl_b`）。
   - `boot_a_android_testkey.img`：取备份 `boot_a.bin`（内容不动）→ testkey `add_hash_footer`（salt/props 取原 boot footer，rollback 1736035200，loc 3，partition_size 100663296）→ 用 `avbtool verify_image` 和 `info_image` 自检。
   - `boot_b_uefi.img`：用改造/编译好的 UniXNU `SILICIUM_UEFI.fd`（含 `WoaEspBridgeDxe` 与 Windows 菜单动作）封装成 `ANDROID!` v4（`ramdisk_size=0`、`kernel_size<4MiB`）→ testkey `add_hash_footer`（同上参数）→ 核对满足 `Tb710fuSlotDetectUefiSlot` 检查的字节偏移（前 4096 字节内可见 `"ANDROID!"` + offset 8 `kernel_size` + offset 12 `ramdisk_size=0`）。
   - `vbmeta_a.img`（基于备份 `vbmeta_a.bin`：boot 链换 testkey；若做了 autoslot 则换 `odm` hashtree descriptor；testkey 签，pad 到 65,536 B）与 `vbmeta_b.img`（同理基于备份 `vbmeta_b.bin`）。若 `vbmeta_b` 有 `init_boot_b`/`vendor_boot_b` hash descriptor 而我们没改这两个分区内容，则描述符保持原样即可通过。
   - `w_esp.img`：512 MiB 4K 扇区 FAT32，含 `/EFI/WOA/mu-p1-win11.bin`、`/EFI/Microsoft/Boot/BCD`（原始含 sentinel 模板或已填好我们固定 GUID 的 BCD）、字体、`/EFI/BOOT/BOOTAA64.EFI`，以及新增的 `/EFI/UniXNU/woa_boot.efi` 与 `/EFI/UniXNU/unixnu.toml`。
   - GPT 构建脚本：以备份 `gpt_main0.bin` 为基线生成新的 LUN0 主/备 GPT 文件（不碰设备内存里现算：`bytearray` 改条目 → 重算 entries CRC 与 header CRC → 写 `.bin` 文件 → 校验主备 CRC 正确后再发 `edl ws`）。
3. **9008 分步刷写与单步验收（每一步都读回 sha256）**
   - 建议先只改 GPT 布局 + `w_esp`/`windows`/`userdata` 内容 + `abl_a`/`abl_b`，**先把 `boot_a`/`vbmeta_a` 做成双兼容安卓态**，验证一次「B active + LUN2 → UniXNU 菜单 → 选安卓 → Android `_a` 正常进系统（此时 Windows 分区先留空，不进 Windows）」。
   - 再写 `w_esp` 和 `windows`（把 `userdata.raw` 写到 `windows` 起始 LBA），写 `boot_b`（UEFI）和 `vbmeta_b`（最后写 vbmeta）。
   - 设初始状态为 **B active + `setbootablestoragedrive 2` + 清 `misc`** → reset → 进 UniXNU 菜单。
4. **验收 Windows 链路（首次启动预留 25 分钟）**
   - 菜单默认倒计时进 Windows → `woa_boot.efi` 打印/串口输出 GPT/BCD 修补结果 → 跳 Mu → Windows Boot Manager → 桌面自动登录。
   - 首启期间**不要按电源/拔线**：会自动 `diskpart` 扩 C: 到 ~150.2 GiB、装 14 项驱动、自动重启一次。因为重启后 `bBootLunEn` 仍为 2，会回到 UniXNU 菜单，**默认项是 Windows 且 timeout=5~8s**，所以倒计时结束会自动续进 Windows 完成第二次进桌面。
   - 进桌面后检查：C: 容量约 150 GiB、显示/触控/Wi-Fi/声音正常；给 Administrator 设密码。外接 USB 鼠标若异常，按原 WoA README 提示执行 USB Host Fix（原 zip 已删，仓库 `TB710FU-WOA-unlockfree` 里有 `TB710FU-USB-Host-Fix-20261212.zip` 可下载）。
5. **Android 侧验证与驻留**
   - 菜单选「启动安卓」→ 进 Android `_a`，确认 `ro.boot.slot_suffix=_a`、`/data` 可用（存储空间应显示 ~60 GiB 可用/总量约 64 GB 级）、首次开机加密完成。
   - adb push 三个脚本 + `timer` + 对本机 `boot_a.bin` 校验生成的 `timer.conf` + `ksud` 到 `/data/local/tmp/` 并 `chmod 755`；把 odm `autoslot` 镜像 + 对应 `vbmeta_a` 在 9008 写入（先写 odm，最后写 vbmeta_a）。
   - 验证 `autoslot.log` 出现 `setActiveBootSlot(1)` 返回 `00000000`、`Feature 'su_compat' set to 0`、`enforce=Enforcing`，且 `adb shell su -c id` 报 `inaccessible or not found`；然后 `adb reboot` 约 12.8s 出现 `TB710FUUEFI001` 串口与 UEFI 菜单。
6. **回退方案（恢复原厂 519 单系统）**
   - 走已验证的全量恢复：9008 写入备份 6 个 LUN 的 `gpt_main*` + `gpt_backup*`，核对表与 `backup.json` 的 `table`（105 项）一致，逐 LUN 写回 104 个分区镜像，清 `metadata` 全 64 MiB 与 `userdata` 前 64 MiB，`setbootablestoragedrive 1`（回 A 槽），reset。恢复后 Android 首次开机会重建加密 `/data`（个人数据已丢，系统完整回原厂）。

---

## 七、可能影响启动兼容性的风险与前提（逐条对应规避）

1. **ABL 信任链与回滚索引（最容易红字回 fastboot 的点）**
   - `abl_a` 与 `abl_b` 都必须换 CN279（只信 testkey）。如果只换 `abl_b` 而 `abl_a` 保留 519 原厂 ABL，那么切回安卓 `_a` 时原厂 ABL 不认 testkey 签的 `vbmeta_a` → `slot-unbootable:a=yes`、红字回 fastboot。
   - `vbmeta` 必须是**原厂完整描述符布局**（不能只用 3 个描述符的“最小 vbmeta”），且 `boot` 链公钥换 testkey、`rollback_index_location = 3`，`boot_a`/`boot_b` 的 AVB footer `rollback_index` 必须 ≥ 设备 RPMB 值（本机 `rb[3] = 1736035200`），显式传 `--rollback_index_location 3`（`woa_unlockfree.py` 实测 location 0 会红字失败）。本机其它 rollback 参考值：`loc0=0`、`loc1=1`、`loc2=1788566400`（`vbmeta_system` 等保持原厂不要降级重签低索引）。
   - `boot_a` 内容必须保持原厂内核/ramdisk 字节不变，只重签 footer；若误改 `init_boot_a`/`vendor_boot_a`/`dtbo_a`/`odm`/`super` 内逻辑分区而不同步更新 `vbmeta_a`（或 `vbmeta_system_a`）对应描述符，AVB 会失败。
   - 每次刷机前核对当前 GPT 和 `init_boot`/`odm` 是否与构建 `vbmeta_a` 时所用备份一致；不一致就基于**当前机器实读**的分区与描述符重新构建。

2. **GPT TypeGUID 冲突（WoA `woa_prep` 是最大隐患）**
   - 原版 `woa_prep.c` 会把 `super` 改成 ESP、把 `userdata` 改成 Basic Data。在双系统里只要跑一次原版 `woa_prep`，安卓的 `super` 类型就错了（安卓 super 原厂 TypeGUID 是 `89a12de1-5e41-4cb3-8b4c-b1441eb5da38`——注意 `tb710fu-dualboot` 的 `02-dualboot.md` 手抄成了 `e12da189…`，以二进制备份里的真实值为准），`userdata` 类型也被改，后续启动极易挂掉。
   - 同样，`woa_unlockfree.py` 的 `flash`/`_reshape_userdata_full` 会删 `metadata` 并把 `super`/`userdata` 合并——**严禁直接跑它的 `flash`**。只能走为本方案专门写的 GPT/prep 逻辑。

3. **UFS `bBootLunEn` 与活动槽必须一致，且 LUN1/2 的 XBL 链路**
   - 只写 GPT 把 B 设为 active 但 `bBootLunEn` 仍为 1 → 重启必掉 fastboot；反过来 A active + LUN2 也一样。切槽必须用 UEFI 的 `Tb710fuSlotSetActive`（内含 SetBootLun）、安卓里的 Boot Control HAL `setActiveBootSlot()`（AOSP HAL 会同时改 GPT 和 UFS boot LUN）或 EDL 双写。
   - `boot_b` 的 `kernel_size` 若因以后换更大的 UEFI FD 超过 4 MiB，会被 `Tb710fuSlotDetectUefiSlot` 判成“非 UEFI”，导致菜单「启动安卓」提示“无法判定固件槽”。编译时若往 3 MiB FD 里加驱动/内嵌文件导致超限，优先压缩/精简 FV（当前 WoA 的 `mu-p1-win11.bin` 是 4 MiB+shim，不要照抄它的 kernel_size 阈值），保证 `boot_b` 的 `kernel_size < 4 MiB`。

4. **UniXNU UEFI 对 LUN0 文件系统访问的前提**
   - 原版 `Tb710fuUfsDxe` 的自定义 BlockIo GUID 意味着不补桥接驱动就看不到 `w_esp` FAT；桥接驱动上线后，`PartitionDxe` 会尝试给 LUN0 所有 GPT 分区建 BlockIo handle——必须确保 `Tb710fuUfsDxe` 的读写回调（含 UFS Sleep 唤醒后的状态、4 KiB block、SMMU SID `0x60` 直通）在多分区并发读写和 BDS 枚举下稳定，尤其切槽/重启前已完成 `ExitBootServices`（`Tb710fuUfsDxe` 已注册 ExitBootServices 事件恢复 UFS 状态，我们的桥接驱动复用同一底层函数时不应另注册冲突的 ExitBootServices 回调去重复关 UFS）。
   - CDC 与 USB Mass Storage 互斥（`BOOT_TARGETS.md` 注明 USB Device 同一时刻只服务一个客户端），所以进 UEFI 串口发命令时不要同时让电脑挂载 UEFI U 盘模式。

5. **BootShim / Mu UEFI 交接（`woa_boot.efi` 的核心技术风险）**
   - `mu-p1-win11.bin` 是裸 ARM64 `BootShim.S`（`_Head` 里 `adr x1, _Payload` + `beq _Start` + `.ascii "ARM\x64"`），**不是 `MZ` PE32+ EFI 镜像**，所以不能直接对它 `gBS->LoadImage`（会 `EFI_UNSUPPORTED`）——必须先 `LoadImage` 一个标准 PE `.efi`（`woa_boot.efi` 或 U-Boot），再由它跳转 BootShim。
   - 跳转前必须完成 `ExitBootServices`（否则 UEFI 定时器/事件会在 Mu 启动后触发，而 UniXNU 自己的 FD 代码已被复制覆盖到 `0xA7100000`），执行跳转的代码驻留在 `0x980100000`（`RAM_Low0`）不被覆盖。调用前需按 `booti` 语义处理 **MMU / D-cache / 中断屏蔽**（BootShim 内部只做 `dc cvac` 清 FD 区、`ic iallu`、`dsb sy`/`isb`；若调用者 MMU 开且 D-cache 未清理，BootShim 对 `x1` 源地址读到的可能是旧内存或未对齐映射）。建议在跳转汇编里先关 IRQ/FIQ，清理加载缓冲与栈区 cache，关闭 MMU 和 D-cache（或保持 MMU 1:1 identity 映射并关闭 D-cache 后 `dsb sy`/`isb`）再 `br` 到 `0x980100000`。
   - **`x0` FDT 兼容性**：WoA 原版用 U-Boot `booti ... - ${fdtcontroladdr}` 传的是 **U-Boot 控制设备树**（`sm8650-lenovo-tb710fu-u-boot.dtsi` 编进 U-Boot 的 DTB，含 Pogo LDO 等 regulator 节点），而 `gFdtTableGuid` 给出的是 ABL 传给 UniXNU 的 FDT。若 Mu UEFI 启动报缺节点/电源轨不对，就从 WoA `boot_a.img`（或 `u-boot.bin` 尾部）提取其内置 DTB，在 `woa_boot.efi` 里把它放到一块保留内存（如 `0x980080000` 附近不冲突的已分配区域），`x0` 传它的地址。
   - **退路（若 BootShim 直跳不顺）**：让 `woa_boot.efi` 改为把 U-Boot（改造了 `w_esp`/`windows` 名称的 `u-boot.bin`）按其链接地址载入并跳转，交给 U-Boot 现成的 `boot_win11`（`win11_clear` + `woa_prep` + `fatload w_esp` + `booti`）完成后续——牺牲一点启动速度换与原版 WoA 完全一致的内核引导环境。

6. **Android 数据加密与 `/data` 完整性**
   - `userdata` 缩容后，旧的加密 `/data` 元数据与新分区大小不匹配，**绝不能把旧 `metadata` 或旧 `userdata` 镜像写回去**（还会导致 Gatekeeper -30 / 密码校验异常，见 hyperos 文档 `lessons.md` 关于 userdata 防回滚/TEE 的警告）。保持 `metadata` 分区在 GPT 中、内容清零，Android 首启会自行格式化 `userdata`（ext4/f2fs）并建立新的 FBE 加密。首启前确保电量充足，不要在格式化期间断电。
   - `/data/local/tmp/` 在首启格式化后会清空，autoslot 脚本与二进制要**在首次进桌面之后再 push**。每次 Android OTA 或改 `boot_a` 都会让 `timer.conf` 内核 profile 失效，必须先重新推导（本方案禁止 OTA）。

7. **槽位重试耗尽与自动驻留失败的安全网**
   - ABL 每次启动会扣 `tries_remaining`、清 `successful`；如果 Windows 重启链没有正确刷新 `_b` 的槽位属性，连续重启约 7 次后 ABL 可能回退到 `_a`（Android）或进 fastboot。处理：① `WoaPrep` 每次进 Windows 前刷新 `_b` 成功位/重试数（byte 54 |= `0x40|0x30` 且清 `0x80`，保留 active 位，不改动 `_a`）；② 若偶发掉回安卓，Android 的 autoslot 又会在 20 秒内把活动槽切回 B，下一次重启自愈回 UEFI 菜单。
   - 若 Android 的 TimerRoot 偶发未命中（如开机太忙），仓库经验是 `sleep 10` 已足够；若该次没切回 B，重启会再进一次 Android，下一次自动重试即可（不会卡死循环丢砖）。真正卡死时 UEFI 菜单的 EDL 9008 项或「关机+音量上插线」/「fastboot 里按住音量+执行 `fastboot reboot`」（见本地 README 第 185 行）可进 9008 救援。

8. **旧实验遗留问题与硬件兼容前提**
   - `README-文件说明.md` 提到 12-23 白天的 U-Boot/Android 实验期间见过 `qcom_scm_pas_auth_and_reset` 失败引发 `remoteproc-spss` panic（根因未定位，当时涉及槽名互换/CN279/vbmeta/U-Boot `booti` 混合实验）。本方案不走 U-Boot `booti` 启动 Android、不互换槽名，尽量贴近原厂 `abl → boot` 路径；但引入 CN279 `abl_a` 替换 519 `abl_a` 后，仍需观察 Android 首启及重启 3 次以上是否稳定（留意 `/sys/fs/pstore` 或 ramoops 有无 SPSS panic 痕迹）。
   - 本方案分区与容量按 **8+256 GB** 机型（`SM8650_8+256_61`，LUN0 = 61,390,848 扇区）精确计算，**不可直接套到 512 GB 或其它容量型号**（换机型须重读 `gpt_main0.bin` 的 `last_usable_lba` 重新算尾 LBA）。
   - WoA 本身已知不支持：原装 Pogo 键盘（源码标注实验性，触控板轻触延迟）、USB-C DP 投屏、指纹、蓝牙 SCO/HFP 通话、手写笔压感/侧键；Windows 驱动使用测试签名（`testsigning`/`nointegritychecks` 开启），切勿开 Windows Update 自动更新。
   - 操作风险底线：**永不擦写** `persist / modemst1 / modemst2 / fsg / fsc / devinfo / frp / keystore / ssd / secdata / uefivarstore / cdt / ddr`；所有 EDL 写入要求**全新 9008 会话（Sahara 能读出 `chip_serial`）**并做写后读回校验；改 GPT 时主表与备份表都要写并各自重算 CRC；任何脚本临时缓冲补丁必须先落盘成文件再 `edl ws`（`README-恢复说明.md` 记录过“只改了内存 bytearray 结果刷出去原文件”的翻车教训）。

---

## 附录：参考资料获取方式（本次实际获取情况）

- 两个目标仓库 `git clone` 在当前网络下 `direct` / `pin` / `mirror` 全超时，随后通过 `github-web-skill` 的 `get --url`（`direct` 通道直连 `codeload.github.com` zip 与 `api.github.com`）及 `raw.githubusercontent.com` 成功取回源码与文档（`dualboot.zip` 流式下载在二进制镜像处被截断，已改从 `raw.githubusercontent.com` 逐文件拉齐全部文本文件）。
- 参考源码与仓库文件树已缓存在本工作区 `D:\shuaji\_repos\` 下（含 `dualboot_src`、`unixnu_uefi_src`、`unlockfree` 及各参考 README/脚本），便于后续编写脚本时直接核对源码。

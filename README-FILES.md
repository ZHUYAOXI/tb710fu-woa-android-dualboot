# D:\shuaji 工作区文件说明

> 更新：2026-12-23 晚（清理后）
> 设备：联想 TB710FU（小新 Pad Pro GT，SM8650，8+256）
> 当前系统：**原厂 ZUXOS 1.5.04.519 单系统（Android 16）**
> `ro.build.display.id = TB710FU_CN_OPEN_USER_Q00019.0_A16_ZUXOS_1.5.04.519_ST_260923`
> `slot = _a`，`verifiedbootstate = green`，`sys.boot_completed = 1`，adb 可用
> `/data` 215G，已加密（首次开机后已用 5.0G）

2026-12-23 白天做了一整天的 WoA（Windows 11 ARM64）+ Android 双系统、U-Boot 引导实验，最后全部放弃，
晚上用 12-17 的原厂备份**全量恢复**回 519 单系统并正常开机。之后清理了工作区：**只保留
① 原厂 Android 519 全量备份　② woa-stage 的 WoA 刷机材料　③ flashkit 工具链 + WoA 解锁脚本 + 说明**。
其余实验产物（`_work_android` 64.7GB、`tb710fu-woa-direct-20261212` 16.11GB、临时 zip、日志等）全部删除。
清理后 D 盘空闲约 132 GB。

---

## 目录一览

```
D:\shuaji\
├─ README-文件说明.md        ← 本文件
├─ README-恢复说明.md        ← 2026-12-20 写的旧说明（历史文档；里面不少路径已不存在，以本文件为准）
├─ TB710FU-WOA-unlockfree\   ← WoA 免解锁刷机脚本（几十 KB）
└─ _tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\   ← flashkit 刷机工具包（非 work 部分 0.55 GB）

_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\
├─ runtime\  (554.9 MB)   自带 Python：runtime\windows-x64\python\python.exe（带 edlclient 等）
├─ tools\    (1.5 MB)     tb710fu.py 及 tb\ 下的实现（sources / layout / flash 等）
├─ kit\ docs\ extras\ firmware\ hyperos\ …   kit 原带
├─ README.md 等           kit 原带文档
└─ work\
   ├─ backup\YOUR_DEVICE_SERIAL-20261217-144319\   ★ 原厂 Android 519 全量备份（22.26 GB）
   └─ woa-stage\                             ★ WoA 刷机材料（28.36 GB）
```

**怎么跑脚本**（用 kit 自带的 Python）：

```powershell
$py = 'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\runtime\windows-x64\python\python.exe'
& $py -X utf8 'D:\shuaji\_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\tools\tb710fu.py' --help
```

需要 9008 的操作（备份 / 刷机 / 恢复）：拔线 → 长按电源 15–20 秒关机 → 按住音量＋ → 插 USB。
刷机有风险：动手前把 `backup\` 里的东西再拷一份到别处。

---

## 1) 原厂 Android 519 全量备份

`_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\work\backup\YOUR_DEVICE_SERIAL-20261217-144319\`

- 2026-12-17 14:43 从本机 9008 读出（芯片序列号 `YOUR_DEVICE_SERIAL`）；`backup.json` 记
  `slot: _a`、`complete: true`、`finished: 2026-12-17T14:56:54+0800`。
- **118 个文件，22.26 GB**：
  - `super.bin` 20,401,094,656 B（19 GiB）—— 原厂 519 的 super（system / system_ext / product / vendor / odm / vendor_dlkm / system_dlkm）
  - 103 个其它分区镜像：`boot_a/b`、`vbmeta_a/b`、`vbmeta_system_a/b`、`init_boot_*`、`vendor_boot_*`、
    `dtbo_*`、`recovery_*`、`pvmfw_*`、`abl_*`、`xbl_*`、`tz_*`、`hyp_*`、`modem_*`、`dsp_*`、`misc`、
    `metadata`、`persist`、`frp`、`keystore`、`proinfo`、`devinfo` ……
  - 12 个 GPT 文件：`gpt_main0..5.bin`、`gpt_backup0..5.bin`（6 个 LUN 的主 / 备分区表）
  - `backup.json`（每个文件的 bytes + sha256，`table` 是原厂 105 条分区表）、`SHA256SUMS`
- **不含 userdata**（214.7 GiB 太大没备份，`skipped` 里记着）。恢复后 userdata 会被清空，首次开机 Android 自己
  格式化 + 加密。
- 恢复全量（2026-12-23 晚做过）：先写 6 个 LUN 的 `gpt_main*` + `gpt_backup*`，核对表 == `backup.json` 的
  `table`；再逐个 LUN 用 `edl wl` 写 104 个分区；读回校验关键分区 + `super` 头；清 `metadata` 全 64MiB、
  `userdata` 前 64MiB；`setbootablestoragedrive 1`；reset。**当时的一次性脚本已随清理删除**。
- flashkit 自带的 `tb710fu.py restore` 只写「当前槽启动链 + super」，而且要求当前 GPT 与备份一致；
  要全量恢复得自己做上面那套（或重写脚本）。
- `backup.json` 的 `items` 里带 sha256，可用来校验文件有没有坏。

---

## 2) WoA 刷机材料　`work\woa-stage\`（28.36 GB）

2026-12-17 准备的 WoA 用镜像/材料（12-23 清理时只留了这一套 WoA；另一套 16GB 的 WoA 直刷包已删）。

| 文件 | 大小 | 说明 |
|---|---:|---|
| `userdata.raw` | 30,064,771,072 B（28 GiB） | WoA 的 Windows 数据分区镜像（NTFS C:） |
| `super_esp.raw` | 285,212,672 B | WoA 的 ESP（FAT，含 /EFI/WOA/…） |
| `boot_a_resign.img` | 100,663,296 B | WoA 的 U-Boot（放进 boot_a，testkey 重签） |
| `abl_a_cn279.img` | 1,048,576 B | CN 17.0.04.279 的 ABL（只信 AOSP testkey 的那把） |
| `vbmeta_a_woa_merged.img` | 65,536 B | 合并版 vbmeta_a（原厂描述符 + 当时 init_boot/odm 的描述符；boot 链公钥 → testkey） |
| `vbmeta_a_full.img` | 65,536 B | 12-17 原厂态做的旧版 vbmeta（对不上后来的 init_boot / odm） |
| `manifest.json` | 2,299 B | 这套材料的清单（大小 / sha256 / rollback 索引 / 原厂 sha 等） |
| `manifest.json.orig_vbmeta_full` | 2,293 B | 上面 manifest 的旧版备份 |
| `gptfix\primary.bin` `backup.bin` `primary.rb.bin` `backup.rb.bin` | 32,768 B ×4 | 12-17 修 boot_a 属性用的 GPT 补丁副本（含读回副本） |

用法/原理见 `TB710FU-WOA-unlockfree\README.md` 和旧的 `README-恢复说明.md`（以当时为准）。
**注意**：设备现在是 519 单系统，再装 WoA 会再次改 GPT / 分区；这次踩的坑（见下）要先想清楚。

---

## 3) `TB710FU-WOA-unlockfree\`（WoA 免解锁脚本，几十 KB）

- `woa_unlockfree.py` —— 主脚本：check / flash 等，用 testkey 给 vbmeta / boot 重签，绕过锁
- `sparse_tool.py` —— sparse 镜像处理
- `assets\avbtool.py`、`assets\testkey_rsa4096.pem` / `.bin` —— AVB 工具 + AOSP testkey（公开测试密钥）
- `README.md` —— 原理 / 步骤
- `__pycache__\` —— Python 缓存（可删）

---

## 4) flashkit 工具链

`_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64\`

- `runtime\windows-x64\python\python.exe`：自带 Python（含 edlclient），本工作区的脚本都用它跑：
  `...\python.exe -X utf8 <脚本.py>`
- `tools\tb710fu.py`：flashkit 的 CLI（check / backup / pull / flash / restore / restore-stock …）
- `tools\tb\*.py`：tb710fu.py 的实现（sources / layout / flash 等）
- `kit\`、`firmware\`、`docs\`、`extras\`、`runtime\` …：kit 原带内容
- `work\` **只剩** `backup\` 和 `woa-stage\`（`device\` 日志、`woa-fix\` 已删）

---

## 5) 这次（2026-12-23）的结论 / 注意事项

- 当天做过：A/B 槽分区名字整体对调、vbmeta 用 testkey 重签、CN279 ABL、U-Boot 菜单 + U-Boot fastboot +
  `fastboot boot` 下发 boot image + `booti` 启动 Android 内核（`fastboot_bootcmd` 钩子）等，均**未成功**；
  最后从 12-17 备份全量恢复回 519 单系统，一切正常。
- **旧双系统布局空间严重不足**：当时 super 只有 16.40 GiB，装 7 个 519 逻辑分区（17,602,011,136 B）后
  **只剩 5.4 MiB**；/data 只有 2.71 GiB，而现在首次开机后 /data 就用了 5.0 GiB。这很可能是之前
  （即便绕过其它启动问题）也起不来的重要原因——以后别再压到这么小。
- 期间见过 `qcom_scm_pas_auth_and_reset` 失败导致 `remoteproc-spss` panic（SPSS 认证失败），根因未定位。
- 恢复后：super 19 GiB、userdata 214.7 GiB、/data 已加密、`boot_completed=1`，adb 可用（`YOUR_ADB_SERIAL`）。
- 若以后还要动设备：先想好回退路线（backup 完整在），不要在没有备份的情况下大改 GPT。

---

## 6) 已删除（如需可重新下载 / 重建）

- `_work_android\`（当天全部实验脚本、日志、parts_a/parts、恢复临时文件与硬链接等，~64.7 GB）
- `tb710fu-woa-direct-20261212\`（WoA 原版直刷包，16.11 GB）
- `_tools\downloads\`、`_tools\tb710fu-hyperos\`、`_tools\woa-src\`
- `_drivers\`、`out\`、`TB710FU-USB-Host-Fix-20261212.zip`、`TB710FU-WOA-unlockfree-v1.0.zip`、
  `win刷机脚本修复-覆盖原文件(.zip)`、`windows usb键鼠不能用请下载到平板后执行\`
- `HANDOFF-20261223-1849-slotb519.md`、`monitor_after_stocka.ps1` 等临时文件
- `flashkit\work\device\`（EDL 日志）、`flashkit\work\woa-fix\`

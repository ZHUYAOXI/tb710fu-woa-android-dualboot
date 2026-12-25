# TB710FU Windows 11 ARM64 + Android 双引导（UniXNU UEFI）

Lenovo 小新 Pad Pro GT **TB710FU / SM8650** 上的 Windows 11 on ARM64 与 ZUXOS 原厂 Android 双系统方案。B 槽使用**自编译 UniXNU UEFI** 引导（不使用 U-Boot 绕过），实现设备内双向切换，日常不依赖电脑、adb 或 9008。

> ⚠️ **风险提示**：本方案涉及 9008/EDL 底层分区表与引导槽修改，操作失误可能导致设备变砖或数据丢失。刷写前请完整备份，并严格按文档逐步执行。**严禁在 900E（panic dump 模式）刷写**。本仓库仅供已有设备研究与复现参考，不提供系统镜像、签名密钥或原厂备份。

## 分区与切换机制

- UFS 256GiB，4K 扇区，LUN0：`userdata` 固定 **64GiB**（`5105064..21882279`）、`w_esp`（`21882280..21951911`）、`windows` 约 **150.45GiB**（`21951912..61390842`）；`super` 不改写。
- **双 GPT 视图**：Android 侧 `w_esp`/`windows` 用自定义 TypeGUID 以通过高通 XBL/TZ PAS 校验；Windows 侧用标准 ESP / Basic Data GUID 才能挂载分区。切换系统时由 B 槽固件写入对应的 LUN0 表。
- **A/B 四层状态**：LUN0 GPT + LUN4 槽属性 + UFS `bBootLunEn` + `misc` BCB。
- **Windows → Android**：重启进 UniXNU 菜单，选择 Android，固件自动恢复 Android 态 GPT 与槽位。
- **Android → Windows**：桌面「切 Windows」App，或长按音量下 ≥3 秒；odm 自启服务临时提权 → boot HAL `setActiveBootSlot(1)` → 关闭 root → 重启 → B 槽固件写 Windows 态 GPT 并引导 Windows。
- **Windows 启动守护 `GuardWindowsSlotState()`**：每次启动强制 `boot_b=0x7f`、`boot_a=0x7a`、`bBootLunEn=2` 并清 BCB，防止 Windows 崩溃后 XBL 回退 A 槽触发 PAS/900E。

## 文档入口

| 文档 | 用途 |
|---|---|
| [TB710FU-从零复刻完整指南.md](TB710FU-从零复刻完整指南.md) | 从原厂单系统开始的完整单篇复刻指南（推荐主文档） |
| [TB710FU-从零复刻完整指南-自备下载版.md](TB710FU-从零复刻完整指南-自备下载版.md) | 不含资源包、由接收方自下载依赖的版本 |
| [TB710FU-DUALBOOT-TASK.md](TB710FU-DUALBOOT-TASK.md) | 可直接交给智能助手执行的分步任务书 |
| [TB710FU-DUALBOOT-DESIGN.md](TB710FU-DUALBOOT-DESIGN.md) | 架构与技术原理设计文档 |
| [TB710FU-CHANGELOG-APP.md](TB710FU-CHANGELOG-APP.md) | Android 切换 App 与守护逻辑修复变更说明 |
| [TB710FU-dualboot-bundle-manifest.txt](TB710FU-dualboot-bundle-manifest.txt) | 完整资源包条目清单（资源包另行获取） |

## 目录结构

- `_repos/unixnu_uefi_src_new/Platform/Lenovo/tb710fuPkg/`：自研 UniXNU UEFI 平台包（UFS DXE、菜单、槽位库、GPT 表、Windows 内核跳转）。
- `work_dl/`：EDL 会话、分区表/镜像构建、刷写、切表、设备内切换部署脚本。
- `work_dl/android_switch/`：Android「切 Windows」App 源码、构建脚本与已签名 APK。
- `work_dl/temp_root/`、`work_dl/dualboot-artifacts/scripts/`：odm 自启、临时提权、autoslot 与切换脚本。
- `TB710FU-WOA-unlockfree/`：参考的上游 WoA 解锁工具源码（不含私钥）。

## 脱敏与自备依赖

本公开仓库**不包含**原厂系统镜像、Windows 镜像、第三方工具链、预编译固件、资源包或任何测试私钥；已将所有设备序列号与 adb 序列号替换为 `YOUR_DEVICE_SERIAL` / `YOUR_ADB_SERIAL`，复现前请按实际设备替换。脚本中的 `D:\shuaji` 为原构建根目录，按主文档要求保持解压根目录一致或自行调整路径。

## 致谢

参考上游项目：`ZHUYAOXI/tb710fu-dualboot`、`ZHUYAOXI/TB710FU-WOA-unlockfree`、UniXNU UEFI、Mu-Silicium、KernelSU / TimerRoot-Next。

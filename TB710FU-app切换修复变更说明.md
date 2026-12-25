# TB710FU「切 Windows」app 触发链路修复变更说明

> 变更日期：2026-12-25
> 适用设备：联想小新 Pad Pro GT TB710FU / SM8650（验证序列号 `YOUR_DEVICE_SERIAL`，adb `YOUR_ADB_SERIAL`）
> 关联包：`TB710FU-dualboot-repro-bundle.7z`（本变更已并入该总包）
> 影响范围：仅 Android 侧切换 app 与 `autoslot.sh` 触发信号通道；**未改动 UniXNU 固件、GPT 表、槽位、root 链、Windows/Android 分区数据**

---

## 1. 变更背景

在上一步为平板添加了桌面 app「切 Windows」（`com.tb710fu.switchwin`），目标是点一下按钮即可设备内切到 Windows，无需电脑、adb 或长按音量键。App 本身只写触发标记文件，真正的切换仍由设备上已验证的 `autoslot.sh → to_win_watch.sh + timer fake → ksud → HAL setActiveBootSlot(1) → reboot` 链路完成。

首次实现让 app 写 `/sdcard/.tb710fu_switch`（外置存储根目录）并声称"实测切换成功"。回 Android 后查证发现**该结论不成立**：

- `to_win.log` 中 11:59:58 的 `APP marker seen` 实际来自当时为验证 shell 读写权限而执行的 `adb shell "echo test > /sdcard/.tb710fu_switch"`，属于测试动作误触发；
- 真实点击 app 按钮时，界面状态行报：
  ```
  写入触发标记失败：FileNotFoundException /storage/emulated/0/.tb710fu_switch: open failed: EPERM (Operation not permitted)
  ```
- 根因：Android 11+ 分区存储禁止普通 app（`untrusted_app`）直接写 `/sdcard` 根目录；AndroidManifest 虽声明 `MANAGE_EXTERNAL_STORAGE`，但未在系统设置中授权（且授权也不保证对根目录生效）。`logcat` 亦提示 `Package com.tb710fu.switchwin does not have legacy storage`。

---

## 2. 改动清单

| 文件（包内路径） | 变更内容 |
|---|---|
| `work_dl/android_switch/src/com/tb710fu/switchwin/MainActivity.java` | `markerFile()` 由硬编码 `/storage/emulated/0/.tb710fu_switch` 改为 `getExternalFilesDir(null)/.tb710fu_switch`（即 `/storage/emulated/0/Android/data/com.tb710fu.switchwin/files/.tb710fu_switch`）；同时改为实例方法以调用 `getExternalFilesDir()` / `getPackageName()`；更新文件头注释。点击按钮仍写入带毫秒时间戳的内容，避免重复触发被基线过滤。 |
| `work_dl/temp_root/autoslot.sh` | `MARKER` 改为 app 专属外部目录路径，新增 `MARKER_LEGACY=/sdcard/.tb710fu_switch` 作为兼容回退；marker 轮询子 shell 改为遍历两个路径，并在服务启动时将**已存在 marker 的 mtime 记入基线**，只有出现新的 mtime 才写 `/data/local/tmp/.autoslot_trig`，防止残留标记开机即触发。长按音量下 3 秒的 `getevent | awk` 监听和主切换循环逻辑不变。 |
| `work_dl/android_switch/out/switchwin-signed.apk` | 用修复后源码重新编译签名（aapt2 → javac → d8 → zipalign → apksigner，debug keystore，v1/v2/v3 签名），12.7 KB，已 `adb install -r` 覆盖安装到平板。 |
| `work_dl/android_switch/build.sh`（新增） | 固化手工构建流程（便携 JDK 17 `_tools/jdk/jdk-17.0.21.1+2` + Android SDK build-tools 34.0.0），无需 Gradle。 |
| `work_dl/android_switch/AndroidManifest.xml` | 未改动；`MANAGE_EXTERNAL_STORAGE` 声明保留但不再依赖（新路径无需任何存储权限）。 |
| `work_dl/pack_repro_bundle.py` | 打包白名单新增 `work_dl\android_switch` 与本变更说明；清单文件直接纳入单次 7z 打包，避免二次追加压缩包自引用。 |

---

## 3. 关键代码差异

### 3.1 app 写标记路径（MainActivity.java）

```java
// 旧：需要分区存储例外，普通 app 写根目录报 EPERM
File dir = new File("/storage/emulated/0");

// 新：app 专属外部目录，Android 11+ 无需权限，shell 身份的 autoslot 可直接读
private File markerFile() {
    File dir = getExternalFilesDir(null);
    if (dir == null) {
        dir = new File("/sdcard/Android/data/" + getPackageName() + "/files");
    }
    return new File(dir, MARKER_NAME);   // MARKER_NAME = ".tb710fu_switch"
}
```

### 3.2 autoslot.sh 新 marker 监听（节选）

```sh
MARKER=/sdcard/Android/data/com.tb710fu.switchwin/files/.tb710fu_switch
MARKER_LEGACY=/sdcard/.tb710fu_switch
(
  LAST=""
  for M in "$MARKER" "$MARKER_LEGACY"; do
    if [ -f "$M" ]; then
      MT=$(stat -c %Y "$M" 2>/dev/null)
      [ -n "$MT" ] && LAST="$LAST $MT"
    fi
  done
  while true; do
    HIT=""
    for M in "$MARKER" "$MARKER_LEGACY"; do
      [ -f "$M" ] || continue
      MT=$(stat -c %Y "$M" 2>/dev/null)
      [ -n "$MT" ] || continue
      case " $LAST " in
        *" $MT "*) ;;
        *) LAST="$LAST $MT"; HIT="$M (mtime=$MT)" ;;
      esac
    done
    if [ -n "$HIT" ]; then
      echo "$(date) APP marker seen: $HIT"
      echo "$(date)" > "$TRIG"
      break
    fi
    sleep 1
  done
) &
```

---

## 4. 验证证据（真机）

部署：`adb install -r switchwin-signed.apk` → `adb push autoslot.sh /data/local/tmp/autoslot.sh` → `adb reboot` 让 init 重新加载服务 → 确认 `init.svc.autoslot=running`、目录 owner 为 `u0_a247`。

真实 UI 点击（`uiautomator dump` 得按钮 bounds `[861,1101][2340,1261]`，`input tap 1600 1181`）：

```
# marker 由 app 进程成功写出
switch 1798171564495
1798171564 660 u0_a247

# /data/local/tmp/to_win.log
Fri Dec 25 12:06:05 CST 2026 APP marker seen: /sdcard/Android/data/com.tb710fu.switchwin/files/.tb710fu_switch (mtime=1798171564)
==== (随后) switch request -> switching to Windows ====
... ROOT STAGE uid=0 ctx=u:r:kernel:s0 ...
... watcher done: rebooting to Windows ...
```

USB 枚举时间线：
- `t+8s` 出现 `USB\VID_1209&PID_0001\TB710FUUEFI001`（COM6，B 槽 UniXNU）
- `t+23s` 串口消失，随后仅见 `Microsoft UEFI 兼容系统`，无 adb / 9008 / 900E → 已进入 Windows

**结论**：点按钮 → app 写专属目录 marker → autoslot 捕获 → 临时 root 切槽 → UniXNU → Windows，全链路设备内完成，全程无电脑/adb 依赖；原「长按音量下 3 秒」触发保留。

---

## 5. 部署与复现命令

```bash
# 1. 安装 app（APK 已随总包提供，或用 build.sh 重编）
adb install -r work_dl/android_switch/out/switchwin-signed.apk

# 2. 部署更新后的 autoslot.sh 并重启加载（init 服务无法用 ctl.stop/start 重启）
adb push work_dl/temp_root/autoslot.sh /data/local/tmp/autoslot.sh
adb shell chmod 755 /data/local/tmp/autoslot.sh
adb reboot

# 3. 开机后确认服务与目录
adb shell "getprop init.svc.autoslot"
adb shell "ls -ld /sdcard/Android/data/com.tb710fu.switchwin/files"

# 4. 验证：桌面打开「切 Windows」点击按钮，观察
adb shell "tail -f /data/local/tmp/to_win.log"
```

---

## 6. 未变更项、限制与回退

- **未变更**：UniXNU 固件（`GuardWindowsSlotState()` 四层守护仍在）、LUN0/LUN4 GPT 表、`bBootLunEn`、A/B 槽、`boot_a`/`boot_b`/`vbmeta`、`userdata`/`windows`/`super` 分区数据、`to_win_watch.sh` 与 `timer`/`ksud` 临时 root 链。
- **限制**：app 只负责 Android → Windows；Windows → Android 仍为「重启 → UniXNU 菜单选 Android」。
- **回退**：若需恢复纯音量键触发，将 `/data/local/tmp/autoslot.sh` 换回不含 marker 监听的版本并重启即可；不影响任何已刷系统。
- **排错**：若点击按钮无反应，先看 app 界面状态行是否显示写入失败，再查 `to_win.log` 是否出现 `APP marker seen`；如 marker 写入成功但服务未响应，确认 `init.svc.autoslot=running` 且 `/data/local/tmp/autoslot.sh` 含 `MARKER_LEGACY`。

---

## 7. 稳定性加固：临时 root 失败自动重试（2026-12-25 12:24）

### 7.1 现象与根因

用户复测「app 切换失效、按键也不行」。查 `to_win.log` 确认**两条触发通道都正常**，失败发生在更底层的 TimerRoot-Next 临时 root 提权：

- `12:18:26 APP marker seen` → 那次 `[+] selinux after write: enforce=1`、`[!] child report missing (n=0)`，SELinux 未关、子进程未拿到 cred；
- `12:20:14` / `12:21:43 VOLUME_DOWN long press` → 最后一次 `[+] selinux after write: enforce=0` 但 `[faker] worker setresuid=-1 errno=1`、`[+] child report uid=2000 euid=2000 setuid(0)=-1 errno=1`、`[!] child did not reach euid 0`；
- 由于没拿到 root，`ksud late-load` 与 HAL `setActiveBootSlot(1)` 无法执行，设备留在 Android；
- 失败还污染内核：`getenforce=Permissive`、残留 `timer` 进程与 `rootd.sock`，日志明确 `fake cred page held; reboot to clean`。

结论：CVE-2026-98260 的 slab/fake-cred 利用存在竞态，单次成功率并非 100%；失败后**必须 reboot 清理内核**才能再次尝试。

### 7.2 改动

| 文件 | 改动 |
|---|---|
| `work_dl/temp_root/autoslot.sh` | 新增 `RETRY=/data/local/tmp/.autoslot_retry` 与 `MAX_RETRY=6`：若切换流程跑完仍未 reboot（= root 失败），递增计数并主动 `reboot` 清理内核；下次开机 init 启动服务时若发现计数 >0 且 <6，自动再触发一次切换，无需用户再次点按钮/按键；成功进 Windows 前由 watcher 清除计数。marker 监听改用 `BOOT_TS=$(date +%s)` 时间基线（只认服务启动后写入的 marker），杜绝残留旧 marker 误触发。 |
| `work_dl/temp_root/to_win_watch.sh` | `su` 等待超时由 180s 缩到 25s；超时即打印 `watcher: root FAILED` 并退出（**不执行 reboot**，交回 autoslot 主循环处理清理与重试）；拿到 root 后先 `rm -f /data/local/tmp/.autoslot_retry` 再切槽 reboot。 |

这样单次漏洞竞态失败会被自动 reboot 清理并最多重试 6 次，全程设备内完成，不依赖电脑、adb 或重刷系统分区。

### 7.3 验证

1. 部署新版 `autoslot.sh` / `to_win_watch.sh`，清除旧 marker 与重试计数，`adb reboot` 清理被污染内核 → 开机后 `getenforce=Enforcing`、无 `timer` 残留、`init.svc.autoslot=running`。
2. `am start` → `input tap 1600 1181` 真实点击按钮：
   - `12:24:54 APP marker seen: .../files/.tb710fu_switch (mtime=1798172693)`
   - `12:24:55 switch request -> switching to Windows`
   - `t+8s` 出现 `USB\VID_1209&PID_0001\TB710FUUEFI001`（COM6，B 槽 UniXNU），`t+13s` 离开 → `Microsoft UEFI 兼容系统`（Windows）
3. 失败自动重试分支未做故障注入（避免再次污染内核），仅做代码审查；若日后出现失败，查 `to_win.log` 的 `auto retry #N` 与 `switch did not reboot` 即可确认。

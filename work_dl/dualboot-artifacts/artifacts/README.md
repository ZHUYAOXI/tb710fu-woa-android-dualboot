# artifacts — 成品文件

> 全部是对 **TB710FU（A=Android 519 / B=UniXNU UEFI+macOS）**、已刷 CN279 ABL + testkey vbmeta 的机器适用的。
> **不要**把它当通用镜像刷别的机器。

| 文件 | 大小 (bytes) | SHA-256 | 刷到 / 放到 |
|---|---:|---|---|
| `odm_autoslot_data.img` | 1585152 | `6ef435257c4e735c51bb0524ca8b6f450ebf1fb1baacd9faeec175a9944984bb` | `odm`（super 的 3 个 extent，用 `scripts/flash_autoslot.py`） |
| `vbmeta_autoslot.img` | 65536 | `d4c13e583c46a882b4a02d03dfe7e00078e832facb33dd5287fb5aaf04efbbb0` | `vbmeta_a`（LUN4 479082 扇区起） |
| `init_boot_debug.img` | 2101248 | `a5c3b9ba929dce09ef62257cb24d8d859d6c241da1d9df9fdc85e13608bcebb5` | `init_boot_a`（LUN4 674870 扇区起） |
| `timer.conf` | 1717 | `9f5da8c821fc263734331cbc457140bb189d904f12a79b511061d5aceb269179` | `/data/local/tmp/timer.conf` |

## 这些文件是怎么来的

### `odm_autoslot_data.img`
原厂 519 的 odm（ext4，1474560 数据 + 16384 tree → 1585152）基础上：

- 删除 `/etc/NOTICE.xml.gz`（腾空间：odm 只有 360 个块、32 个 inode）；
- 新增 `/etc/init/autoslot.rc`（内容 = `scripts/autoslot.rc`，195 字节；xattr `u:object_r:vendor_configs_file:s0`，0644）；
- `avbtool add_hashtree_footer --partition_name odm --partition_size 1585152 --block_size 4096 --salt ecbc5d44… --do_not_generate_fec --algorithm SHA256_RSA4096` → 新 root digest；
- vbmeta_a 里 odm 的 hashtree 描述符被换成新的（`image_size 1474560 / tree_size 16384 / fec_size 0`）。
- e2fsck：`25/32 files, 353/360 blocks`。

### `vbmeta_autoslot.img`
以原厂 `vbmeta_a` 的 23 个 descriptors 为基础，改两处后 **用 AOSP testkey_rsa4096 重签**：

- `init_boot` hash descriptor → `init_boot_debug.img`（image_size 2101248，digest `79d530cc…`）
- `odm` hashtree descriptor → 上面新 odm 的

`avbtool` 的 `parse` 回读：23 desc，image len 8512 → pad 到 65536。

### `init_boot_debug.img`
原厂 `init_boot_a`（8,388,608 分区，实际 image 2,101,248）的 ramdisk 里
`system/etc/ramdisk/build.prop` 追加了：

```
# debug temp root
ro.debuggable=1
ro.secure=0
ro.adb.secure=0
```

然后用 `mkbootimg --header_version 4` 重打包、lz4-legacy 压缩（`lz4 -l -12 --favor-decSpeed`）。
**这个 hack 并没有生效**（`ro.debuggable` 仍 0）——但 `vbmeta_autoslot.img` 的 init_boot hash 是对着它的，
所以这两个必须配着用；想回到原厂 init_boot 就得重签 vbmeta。

### `timer.conf`
由 TimerRoot-Next 的 `tools/derive/cve98260_auto.py` 对我们 **原厂 boot_a.bin** 自动推导（kallsyms + 反汇编 + BTF + IKCONFIG）。
判定 **USABLE**（CVE-2026-98260 未修补）。详见 `docs/04-timerroot-kernelsu.md`。

## 配套脚本（scripts/）的 SHA-256

| 文件 | SHA-256 |
|---|---|
| `autoslot.sh` | `3aa9d75bea854f8f1f50cd9d5b087577b0e03c861dfea0b36e130116d36a0e29` |
| `autoslot_watch.sh` | `399b5ba826ef8080f29d585c5f116e9e5e4c185e8c5996ff5212537f3b9ed74f` |
| `ksu_stage.sh` | `c6cd324725cdc054cbc736e38191dea92974f26c2b94a6e03ffe561df1752376` |
| `autoslot.rc` | `9a11397c0a5d1bbaccbc01c6e69e2200759bae1bd7d4a63c9f0c4b76fdb0613d` |

## 不在仓库里的第三方文件

| 文件 | 来源 | 用途 |
|---|---|---|
| `timer`（334,144 B） | TimerRoot-Next v1.0.0：`app/src/main/assets/timer` 或 APK 的 `assets/timer` | TimerRoot exploit |
| `ksud`（5,427,408 B） | KernelSU v3.3.2 APK 的 `lib/arm64-v8a/libksud.so` | `late-load` / `feature set` |

（第三方项目许可见其仓库；本仓库只记录下载/提取方式，不再分发。）

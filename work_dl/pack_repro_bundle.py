"""生成 TB710FU 双系统可复现资源包（严格白名单，排除所有刷机系统镜像）。"""
import os
import subprocess
import sys

ROOT = r"D:\shuaji"
KIT = r"_tools\flashkit\TB710FU-flashkit-v0.0.7-windows-x64"
OUT = os.path.join(ROOT, "TB710FU-dualboot-repro-bundle.7z")
MANIFEST = os.path.join(ROOT, "TB710FU-dualboot-bundle-manifest.txt")
SEVENZ = r"C:\Program Files\7-Zip\7z.exe"

WORK_TOP = [
    "edl_session.py", "edl_config.json", "edl_cli.py", "fix_b_trust.py",
    "build_layout.py", "build_images.py", "build_esp.py", "build_slot_sw.py",
    "build_android_community.py", "build_vbmeta_b_min.py", "build_unixnu_boot.py",
    "build_unixnu_boot_gz.py", "build_unixnu_win.sh",
    "flash_new_fw_b.py", "flash_macstyle_layout.py", "flash_dualboot.py",
    "flash_android_community.py", "dualboot_switch.py", "deploy_in_device_switch.py",
    "finish_in_device_setup.py", "test_mixed_guid.py", "pc_switch_to_menu_edl.py",
    "restore_android_a_v2.py", "restore_std_guid_b.py", "fv_tool.py", "pe_gen.py",
    "lun0_head40.bin", "lun0_last2.bin",
    "lun4_head40.bin", "lun4_last40.bin", "lun4_back40.bin",
]

BUILD_TOP = [
    "layout_manifest.json", "build_hashes.json", "unixnu_bootshim.bin",
]

KIT_TOP = [
    "AGENT.md", "LICENSE", "README.md", "COMMIT", "CLAUDE.md", "AGENTS.md",
    "flash-windows.cmd", "flash-mac.command",
]

KIT_DIRS = ["runtime", "firmware", "tools", "extras", "kit", "docs"]

ROOT_FILES = [
    "TB710FU-DUALBOOT-TASK.md",
    "TB710FU-DUALBOOT-DESIGN.md",
    "TB710FU-FROM-ZERO.md",
    "TB710FU-CHANGELOG-APP.md",
    "README-RESTORE.md",
    "README-FILES.md",
]

REPO_DIRS = [
    "_repos\\unixnu_uefi_src_new",
    "_repos\\Mu-Silicium",
    "_repos\\llvm-mingw-20261215-ucrt-x86_64",
    "_repos\\unixnu_core",
    "_repos\\DarwinBoot",
    "_repos\\TB710FU-WOA-unlockfree",
    "_repos\\tb710fu-dualboot",
    "_repos\\dualboot_src",
    "_repos\\unlockfree",
]

WORK_DIRS = [
    "work_dl\\platform-tools",
    "work_dl\\pylib",
    "work_dl\\temp_root",
    "work_dl\\dualboot-artifacts",
    "work_dl\\android_switch",
]


def main():
    args = []
    for f in ROOT_FILES:
        p = os.path.join(ROOT, f)
        if os.path.isfile(p):
            args.append(f)
        else:
            print("WARN missing root file:", f, flush=True)

    for d in REPO_DIRS + WORK_DIRS:
        p = os.path.join(ROOT, d)
        assert os.path.isdir(p), p
        args.append(d)

    for f in WORK_TOP:
        p = os.path.join(ROOT, "work_dl", f)
        assert os.path.isfile(p), p
        args.append(os.path.join("work_dl", f))

    # 仅 GPT 表与布局配置，不含任何系统/引导镜像
    for f in sorted(os.listdir(os.path.join(ROOT, "work_dl", "build"))):
        if (f.startswith("l0_") or f.startswith("l4_")) and f.endswith(".bin"):
            args.append(os.path.join("work_dl", "build", f))
    for f in BUILD_TOP:
        args.append(os.path.join("work_dl", "build", f))

    for f in KIT_TOP:
        p = os.path.join(ROOT, KIT, f)
        if os.path.isfile(p):
            args.append(os.path.join(KIT, f))
    for d in KIT_DIRS:
        p = os.path.join(ROOT, KIT, d)
        assert os.path.isdir(p), p
        args.append(os.path.join(KIT, d))

    # 写清单
    with open(MANIFEST, "w", encoding="utf-8") as fp:
        fp.write("# TB710FU 双系统可复现资源包条目清单\n")
        fp.write("# 解压根目录必须为 D:\\shuaji\n\n")
        for a in args:
            fp.write(a.replace("\\", "/") + "\n")
    # 清单在单次打包中一并写入，避免二次追加导致压缩包自引用
    args.append("TB710FU-dualboot-bundle-manifest.txt")
    print("entries:", len(args), "manifest:", MANIFEST, flush=True)

    cmd = [SEVENZ, "a", "-t7z", "-mx=5", "-ms=on", "-y", OUT] + args
    cmd += ["-xr!.git",
            "-x!_repos/Mu-Silicium/Build",
            "-x!_tools/flashkit/TB710FU-flashkit-v0.0.7-windows-x64/work",
            "-x!_repos/unixnu_uefi_src_new/Artifacts/SILICIUM_UEFI.fd",
            "-x!_repos/unixnu_uefi_src_new/Artifacts/SILICIUM_UEFI.fd.sha256"]
    print("running 7z ...", flush=True)
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("7z failed:", r.returncode, flush=True)
        return r.returncode
    print("OK:", OUT, os.path.getsize(OUT), "bytes", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

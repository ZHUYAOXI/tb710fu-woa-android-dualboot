#!/usr/bin/env bash
# Build tb710fu UniXNU UEFI firmware on Windows (Git Bash + llvm-mingw + Mu-Basetools)
set -uo pipefail

REPO=${REPO:-/d/shuaji/_repos/unixnu_uefi_src_new}
MU_ROOT=${MU_ROOT:-/d/shuaji/_repos/Mu-Silicium}
LLVM=${LLVM:-/d/shuaji/_repos/llvm-mingw-20261215-ucrt-x86_64}

export WORKSPACE=$MU_ROOT
export EDK_TOOLS_PATH=$MU_ROOT/Mu_Basecore/BaseTools
export PACKAGES_PATH="$MU_ROOT:$REPO/Platform/Lenovo:$MU_ROOT/Common/Mu:$MU_ROOT/Common/Mu_OEM_Sample:$MU_ROOT/Mu_Basecore:$MU_ROOT/Silicon/Qualcomm:$MU_ROOT/Silicon/Silicium:/d/shuaji/_repos/unixnu_core/package:/d/shuaji/_repos/DarwinBoot"
export CONF_PATH=$MU_ROOT/Conf
export PYTHONPATH=$EDK_TOOLS_PATH/Source/Python
export PATH="$LLVM/bin:$EDK_TOOLS_PATH/Bin/Mu-Basetools_extdep/Windows-x86:$EDK_TOOLS_PATH/BinWrappers/WindowsLike:$EDK_TOOLS_PATH/BinWrappers/PosixLike:$PATH"
export CLANG_BIN="D:\\shuaji\\_repos\\llvm-mingw-20261215-ucrt-x86_64\\bin\\"
export CLANG_HOST_BIN="mingw32-"
export CLANGPDB_DLL="TRUE"
export PYTHON_COMMAND="$(cygpath -w "$(which python)")"
export BASE_TOOLS_PATH="$(cygpath -w "$EDK_TOOLS_PATH")"

mkdir -p "$MU_ROOT/Conf"
[ -f "$MU_ROOT/Conf/tools_def.txt" ] || cp "$EDK_TOOLS_PATH/Conf/tools_def.template" "$MU_ROOT/Conf/tools_def.txt"
[ -f "$MU_ROOT/Conf/target.txt" ] || cp "$EDK_TOOLS_PATH/Conf/target.template" "$MU_ROOT/Conf/target.txt"
[ -f "$MU_ROOT/Conf/build_rule.txt" ] || cp "$EDK_TOOLS_PATH/Conf/build_rule.template" "$MU_ROOT/Conf/build_rule.txt"

cd "$MU_ROOT"
python "$EDK_TOOLS_PATH/Source/Python/build/build.py" \
  -p tb710fuPkg/tb710fu.dsc -a AARCH64 -t CLANGPDB -b "${BUILD_TYPE:-DEBUG}" \
  -D TB710FU_ENABLE_UFS="${ENABLE_UFS:-0}" \
  -D FD_BASE=0xA7100000 -D FD_SIZE=0x300000 -D FD_BLOCKS=0x300 \
  -D ENABLE_SECUREBOOT=0 -D DEVICE_MODEL=0 -D MEMORY_PROTECTION=TRUE -D SHIP_MODE=FALSE \
  -D BUILDID_STRING=tb710fu-unixnu \
  -n "${JOBS:-8}" "$@"

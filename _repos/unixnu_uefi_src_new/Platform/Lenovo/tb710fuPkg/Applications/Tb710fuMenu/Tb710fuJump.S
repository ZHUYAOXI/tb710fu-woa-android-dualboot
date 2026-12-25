/** @file
  TB710FU 菜单 → Mu-Silicium 跳转（U-Boot cleanup_before_linux 风格）。

  Tb710fuJumpToImage (ImageEntry, Fdt)：
    - 关中断、按当前 EL 清 SCTLR.I/C/M；
    - 按 set/way 清洗整个 D-Cache（clean & invalidate）；
    - 失效 I-Cache；
    - 以 ARM64 Linux Image 启动协议跳入：x0 = FDT，x1..x3 = 0。

  set/way 清洗循环取自 U-Boot arch/arm/cpu/armv8/cache.S（ARMv8 示例代码）。
  SPDX-License-Identifier: BSD-2-Clause-Patent
**/

#include <AsmMacroLib.h>

ASM_FUNC (Tb710fuJumpToImage)
  mov   x19, x0                 // image entry (BootShim _Head)
  mov   x20, x1                 // FDT pointer

  msr   daifset, #0xf           // mask all interrupts

  //
  // Disable I-cache, D-cache and MMU for the current EL
  //
  mrs   x0, CurrentEL
  lsr   x0, x0, #2
  cmp   x0, #2
  b.eq  jump_el2
  mrs   x0, sctlr_el1
  mov   x1, #0x1005             // I (bit12) | C (bit2) | M (bit0)
  bic   x0, x0, x1
  msr   sctlr_el1, x0
  b     jump_sctlr_done
jump_el2:
  mrs   x0, sctlr_el2
  mov   x1, #0x1005
  bic   x0, x0, x1
  msr   sctlr_el2, x0
jump_sctlr_done:
  isb

  //
  // Clean & invalidate whole D-cache by set/way
  //
  dsb   sy
  mrs   x10, clidr_el1
  ubfx  x11, x10, #24, #3        // level of coherence
  cbz   x11, dcache_done

  mrs   x16, s3_0_c0_c7_2        // ID_AA64MMFR2_EL1
  ubfx  x16, x16, #20, #4        // FEAT_CCIDX

  mov   x0, #0                   // cache level
dcache_level:
  add   x12, x0, x0, lsl #1
  lsr   x12, x10, x12
  and   x12, x12, #7
  cmp   x12, #2
  b.lt  dcache_skip

  lsl   x12, x0, #1
  msr   csselr_el1, x12
  isb
  mrs   x6, ccsidr_el1

  ubfx  x2, x6, #0, #3           // log2(line size) - 4
  cbz   x16, dcache_ccidx_off
  ubfx  x3, x6, #3, #21          // ways - 1
  ubfx  x4, x6, #32, #24         // sets - 1
  b     dcache_ccidx_done
dcache_ccidx_off:
  ubfx  x3, x6, #3, #10
  ubfx  x4, x6, #13, #15
dcache_ccidx_done:
  add   x2, x2, #4
  clz   w5, w3

dcache_set:
  mov   x6, x3
dcache_way:
  lsl   x7, x6, x5
  orr   x9, x12, x7
  lsl   x7, x4, x2
  orr   x9, x9, x7
  dc    cisw, x9
  subs  x6, x6, #1
  b.ge  dcache_way
  subs  x4, x4, #1
  b.ge  dcache_set

dcache_skip:
  add   x0, x0, #1
  cmp   x11, x0
  b.gt  dcache_level

  mov   x0, #0
  msr   csselr_el1, x0
  dsb   sy
  isb

dcache_done:
  ic    iallu
  dsb   sy
  isb

  //
  // ARM64 Linux Image boot protocol: x0 = FDT, x1..x3 = 0
  //
  mov   x0, x20
  mov   x1, xzr
  mov   x2, xzr
  mov   x3, xzr
  br    x19

ASM_FUNC_ALIGN (Tb710fuJumpDead, 4)
  b     .

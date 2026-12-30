# A14 / iPhone 12 mini (iPhone13,1, t8101) — SPTM 24A446 起始分析

方法沿用 sptm-lab（t8110/t8140）的静态分析流程：固件提取 → 哈希校验 → Mach-O/段解析 → 字符串/符号/类型表 → 与后续版本做 diff。

## 设备与镜像

- 设备：iPhone 12 mini = iPhone13,1，SoC A14 = t8101，board-config D52gAP。
- OS：iOS 27.0.1 build 24A446（Google/ipsw.me 元数据同款）。
- IPSW：`iPhone13,1_27.0.1_24A446_Restore.ipsw`（11,127,327,896 B）
- 条目：`Firmware/sptm.t8101.release.im4p`
  - im4p sha256 `fd020710ee88becc1b3da1e8156e73fe69aaa094166d3705f811040c237503bb`（187,580 B）
  - payload sha256 `04a0dd796adf7fee223850fef69816f534e76fbebab1a1b8ae5f02466d8a280f`（187,238 B, LZFSE `bvx2`）
  - Mach-O sha256 `e531396c674ad1be1c8677d1ea283e9be8726cf4cf52598fa68f23e906bad81a`（1,179,680 B, arm64e, MH_EXECUTE, uuid `1693386c1f3a346b906d804e7138b2f1`）
- 公开基线 `ko-k1/silicon` 的 A14 24A446 数据与本机提取哈希一致。

## 段布局（base 0xfffffff027004000）

| segment | vmaddr | fileoff | size |
|---|---|---|---|
| __TEXT | 0xfffffff027004000 | 0x0 | 0x18000 |
| __DATA_CONST | 0xfffffff02701c000 | 0x18000 | 0x8000 |
| __LATE_CONST | 0xfffffff027024000 | 0x20000 | 0x74000 |
| __TEXT_EXEC | 0xfffffff027098000 | 0x94000 | 0x5c000 |
| __LAST | 0xfffffff0270f4000 | 0xf0000 | 0x4000 |
| __DATA | 0xfffffff0270f8000 | 0xf4000 | 0x14000 |
| __BOOTDATA | 0xfffffff02710c000 | 0x108000 | 0x18000 |
| __LINKEDIT | 0xfffffff027124000 | 0x120000 | 0x4000 |

## 第一版观测

- SPTM 版本串：`SPTM-820.0.22|2026-08-08:13:24:32.076410|`（与 t8110 24A446 相同；t8140 24A446 为 820.40.24）。
- 类型名表：file `0x19a38` / VA `0xfffffff02701da38`，68 条（0x00..0x43），列表与 t8140 一致（SPTM_UNTYPED, XNU_DEFAULT, XNU_PAGE_TABLE ... SK_XNU_CONTENT）。
- 40 个 `SPTM_FUNCTIONID_*`（0 LOCKDOWN … 39 OUTPUT_AREA；无 27.3 的 REMAP_REGION_RNX）。
- 存在 retype/GMMU 字符串：`sptm_retype`、`perform_gmmu_tlbi_if_needed`、`Only CPU pages may need a GMMU TLBI on retype`、`issue-gmmu-tlbis-at-retype`。
- 不存在 `verify-gmmu-tlbis-at-sync` / `iommu_read_refcnt`（27.0.1 trust-based TLBI 现状，与 t8110/t8140 一致）。

## 27.2（24B119）对照

- im4p sha256 `a239ab942984c8251a94cc3f1353bb8e5911bd1aa967c61229bcf7b06a685c76`（189,925 B）
- Mach-O sha256 `90f710d8f515d24050eb5a6ebb061fa0a35ea7ecd0b5a921a231bf6592d25539`（1,179,680 B）
- 版本 `SPTM-820.40.24|2026-10-03:14:50:35.671934|`
- 新增字符串：`verify-gmmu-tlbis-at-sync`、`gmmu-tlbi-verification-reg`、`gmmu-tlbi-verification-bit`、`Failed to verify TLBI`、`iommu_read_refcnt` 等；FUNCTIONID 仍为 40。

## DeviceTree（24A446, DeviceTree.d52gap.im4p）

- im4p sha256 `f6994c0a19f5afb0e1fc20a604c873afc399a5901d4e5eeab169005748ea24cf`；解压后 247,756 B（sha256 `1336275e7a908880156d416125f212b915b47715b5a390a33d240e7b11c0e951`），解析 337 节点。
- `/device-tree/arm-io/sgx`：compatible `gpu,t8101`，name，reg。
- **未出现** `issue-gmmu-tlbis-at-retype`（t8140 24A446 的 DT 有 =1），也无 gmmu/tlbi 相关属性。
- 对照：t8110 27.2 DT 才有 `verify-gmmu-tlbis-at-sync` 等验证属性。
- 待验证：t8101 UAT bootstrap 对缺失 issue 属性的默认值 —— 决定 retype 时是否真的发 TLBI（影响 TOCTOU 窗口模型的适用性）。

## 下一步

1. 取 `kernelcache.release.iphone13`（同 IPSW，20,978,972 B）找 libsptm 桩、dispatch/domain enter、XNU 侧 pmap 调用方。
2. 在 t8101 SPTM 里定位类型描述符表（stride 0x90）、retype 处理函数与 UAT+0x80 门控逻辑，核对缺省值。
3. 与 24B119 做函数级 diff，建立 A14 的 fix-oracle。
4. 设备端实验需要先有可用的内核读/写或 DMA 原语（sptm-lab 的 Terminus 用的是 16e 的 ANE KRW 路线），A14 目前只有静态阶段。

## 复现文件

- `fetch_sptm_t8101.py` — 远程 ZIP 范围读取 + 取 sptm im4p
- `fetch_ipsw_entry.py` — 任意 IPSW 条目（ZIP64）提取，用于 DeviceTree 等
- `sptm.t8101.macho` / `sptm.t8101.24B119.macho` — 解压后的 SPTM
- `DeviceTree.d52gap.bin` — 解压后的 DT

---

## Step 1 — kernelcache.release.iphone13（24A446）静态结果

- 条目 `kernelcache.release.iphone13`：ZIP 内 20,978,972 B（IM4P/krnl，`KernelManagement_host-514.2.2`，LZFSE）。
- 解压后 Mach-O 66,535,424 B，sha256 `76e0da7892f11a1ff7265cf217306c1211434682a2f398f6bfd7a042d7611fd4`，arm64e。
- 结构：LC_FILESET_ENTRY 250 个（com.apple.kernel + kexts）；顶层段含 `__DATA_SPTM`（0xfffffff0080dc000, 0x4c000）、`__TEXT_BOOT_EXEC`，无 `__PPL*` 段 → SPTM 构建。
- 基址 `0xfffffff007004000`，VA = 基址 + file offset。
- **libsptm 桩：173 个** `0x00201420` / `0xd4e00000` 两种 domain-enter 操作码各 173 个（均只在 `__TEXT_EXEC`），桩位于约 `0xfffffff00a9e1c04` … `0xfffffff00a9e4df8`（另 `__TEXT_BOOT_EXEC` 各有 1）。
- 每个桩都读 boot flag 字节 `0xfffffff007c535e8`（adrp 0xfffffff007c53000 + 0x5e8）：0 → 老操作码 `0x00201420`，非 0 → 新操作码 `0xd4e00000`。
- 桩两种形态：
  - 通用分发（4 个）：`mov w16,w0; movk x16,#2/#3,lsl#48; mov x10,x1; ldp x0..x7,[x10..#0x30]; adrp x8,flag; ldrb w8,[x8,#0x5e8]; cbnz→new; <old op>; b→retab; <new op>; retab`。即调用方 x0=dispatch id、x1=8 参数数组指针，x16=(selector<<48)|id。
  - 固定 id（169 个）：先调 helper 0xfffffff00a15bcf4（保存 x0..x7/tpidr 状态），`mov x16,#imm`（imm 值 0..50 及 0x0400000000000000/0x0500000000000000），同一 flag 检查，执行 op 后调 0xfffffff00a15bd60 收尾。x0..x7 直接是参数。
- SPTM 镜像内 dispatch 表名字符串 16 个（顺序：XNU_BOOTSTRAP, TXM_BOOTSTRAP, SK_BOOTSTRAP, T8110_DART_XNU, T8110_DART_SK, SART, NVME, UAT, SHART, CPTRACE, HIB, GEN3_DART_XNU, GEN3_DART_SK, T6000_DART_XNU, T8020_DART_XNU, RESERVED2）→ selector 0..15 的可能映射（待校验）。
- kernelcache 里 SPTM 函数名（字符串区 0x3ef5820 起，压缩符号表）：sptm_retype、sptm_get_paddr_type、sptm_get_page_table_refcnt、sptm_paddr_is_inflight、sptm_gen3dart_*、sptm_cputrace_* 等。
- 未做：SPTM 类型描述符表（0x90 stride）、retype 处理函数、UAT bootstrap 缺省值（是否缺 issue-gmmu-tlbis-at-retype 时默认发 TLBI）。

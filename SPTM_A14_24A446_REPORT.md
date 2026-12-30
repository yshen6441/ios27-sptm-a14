# SPTM — iPhone 12 mini (A14/t8101) / iOS 27.0.1 (24A446) 交付报告

> 交付日期 2026-12-30。目标：iPhone 12 mini = iPhone13,1，A14 = t8101，iOS 27.0.1 = 24A446。
> 前置：已持有内核读写（KRW）。本文区分「静态已验证」「推断」「未验证/待设备实验」。
> 标签：**[O]** 二进制观测成立 · **[I]** 推断 · **[D]** 需设备验证 · **[?]** 未解决。

## 0. 速览

- **[O]** 24A446 的 A14 镜像确实是 SPTM/TXM 构建（不是旧文档表里的 PPL）：`sptm.t8101.release.im4p` 存在且哈希匹配公开基线。
- **[O]** t8101 SPTM = `SPTM-820.0.22`，base `0xfffffff027004000`，1,179,680 B，68 个类型（0x00–0x43），40 个 `SPTM_FUNCTIONID_*`，173 个 libsptm 桩。
- **[O]** A14 24A446 设备树里没有 `agx-address-space-mgmt-mode`、没有 `issue-gmmu-tlbis-at-retype`。UAT bootstrap 两条都按缺省 0 处理 → `uat+0x10`(mode)=0、`uat+0x80` bit0=0 → `sptm_retype` 的 GMMU TLBI 门控在 `0xfffffff0270e41b8` 的 `tbz w10,#0` 直接跳过。
- **[O]** 27.2（24B119）给这条线加的 `verify-gmmu-tlbis-at-sync` / `gmmu-tlbi-verification-reg/bit` 在 t8101 的 24B119 设备树里同样不存在 → 27.2 的 TLBI 校验在 A14 上也不启用。
- **[O]** AGXG13P / IOGPUFamily / AGXFirmwareKext* 对 173 个 SPTM 桩没有任何 BL，也没有指向通用 UAT 分发桩的数据指针；173 个桩的 203 个调用点全在 kernel 本体（`0xfffffff00a28…` 一带）。→ A14 的 GPU 地址空间不经 SPTM UAT。
- **[I]** 因此 16e 的「retype 发未验证 GMMU TLBI → GPU 旧映射写 PTE」路线在 12 mini 上缺少前置条件，不能直接移植。
- **[O]** 27.2 的修复点集中在 UAT（TLBI/unmap/destroy/新 Dekker gate）+ `t8020dart_invalidate_tlb` 的重写 → 27.0.1 上真正的候选是 T8020 DART 的 TLBI/unmap 路径。尚未端到端证明。

## 1. 资产

| 文件 | 说明 |
|---|---|
| `sptm.t8101.release.im4p` | 24A446 sptm IM4P，187,580 B，sha256 `fd020710…237503bb` |
| `sptm.t8101.macho` | 解压后 SPTM，sha256 `e531396c…e906bad81a`，`SPTM-820.0.22` |
| `sptm.t8101.24B119.macho` | 27.2 对照，sha256 `90f710d8…6592d25539`，`SPTM-820.40.24` |
| `kernelcache.release.iphone13.decompressed` | 66,535,424 B，sha256 `76e0da78…a042d7611fd4`，250 fileset 项 |
| `DeviceTree.d52gap.bin` / `.24B119.bin` | 24A446 / 27.2 设备树（`DeviceTree.d52gap.roundtrip`） |
| `fetch_ipsw_entry.py` / `fetch_sptm_t8101.py` | 远程 ZIP（ZIP64）单条目提取 |
| `NOTES.md` | 过程笔记 |

基础事实：base `0xfffffff027004000`；`__TEXT` 0x0/0x18000，`__DATA_CONST` 0x18000/0x8000，`__LATE_CONST` 0x20000/0x74000，`__TEXT_EXEC` 0x94000/0x5c000，`__DATA` 0xf4000/0x14000，`__BOOTDATA` 0x108000/0x18000。

## 2. Kernel ↔ SPTM ABI（[O]）

- 173 个 libsptm 桩：`0xfffffff00a9e1c04` … `0xfffffff00a9e4df8`。每个读 boot flag 字节 `0xfffffff007c535e8`（`adrp 0xfffffff007c53000` + `#0x5e8`）：
  - 0 → 旧 domain-enter 操作码 `0x00201420`
  - ≠0 → 新操作码 `0xd4e00000`
- 两种形态：
  - 通用分发 4 个：`mov w16,w0; movk x16,#2/#3,lsl #48; mov x10,x1; ldp x0..x7,[x10]..[x10,#0x30]` → x16 = (selector<<48)|id，x1 = 8 参数数组。
  - 固定 id 169 个：`bl 0xfffffff00a15bcf4`（保存 x0..x7、tpidr、PAC 状态）、`mov x16,#imm`、同 flag 检查、`bl 0xfffffff00a15bd60` 收尾。imm 取值 0..50 以及 `0x0400000000000000`、`0x0500000000000000`。
- SPTM 镜像内 dispatch 表名字符串 16 个，顺序：XNU_BOOTSTRAP, TXM_BOOTSTRAP, SK_BOOTSTRAP, T8110_DART_XNU, T8110_DART_SK, SART, NVME, UAT, SHART, CPUTRACE, HIB, GEN3_DART_XNU, GEN3_DART_SK, T6000_DART_XNU, T8020_DART_XNU, RESERVED2。selector 0..15 与索引的对应 **[I]**。
- 内核符号区（约 `0x3ef5820` 起的压缩符号表）有 `sptm_retype`、`sptm_get_paddr_type`、`sptm_get_page_table_refcnt`、`sptm_paddr_is_inflight` 等名字。

## 3. A14 的门控与设备树（[O]，反汇编）

**UAT bootstrap `0xfffffff0270af72c`**：
- `agx-address-space-mgmt-mode`：缺失 → `mov x8,#0` → `str x8,[uat,#0x10]`（`uat_instance->mode`）
- `issue-gmmu-tlbis-at-retype`：缺失 → `mov w8,#0` → `strb w8,[uat,#0x80]`（判断后 `cmp w8,#0; cset w8,ne`）
- `verify-gmmu-tlbis-at-sync` 等 27.2 属性：在 24B119 的 t8101 镜像里有字符串，但 A14 DT 没有 → 缺省 0

**retype 门控 `0xfffffff0270e41a8`**（retype 函数约 `0xfffffff0270e3fb4` 起）：
```
adrp x8,0xfffffff027092000
ldr  x9,[x8,#0x1b8]      ; UAT state ptr
cbz  x9, skip
ldrb w10,[x9,#0x80]      ; issue flag
tbz  w10,#0, skip        ; A14 恒跳 → 不发 GMMU TLBI
```
之后才做 `class==3` 检查、读 FTE+6 的 GMMU 编码、发 TLBI。A14 上这一步根本到不了。

**设备树对照**：

| 属性 | t8101 24A446 | t8101 24B119 | t8110 27.0.1 | t8140 24A446 |
|---|---|---|---|---|
| agx-address-space-mgmt-mode | 缺(0) | 缺(0) | 1 | 1 |
| issue-gmmu-tlbis-at-retype | 缺 | 缺 | 缺 | 1 |
| verify-gmmu-tlbis-at-sync | 缺 | 缺 | 27.2=1 | 缺 |

（t8110 一栏来自 sptm-lab `lab/dt` 数据。）

## 4. 27.0.1 → 27.2 的 t8101 SPTM 差异（fix oracle，[O]）

370→373 函数，同尺寸 1,179,680 B。按指令序列对齐后的改动：

| 27.0.1 | 27.2 | 身份 |
|---|---|---|
| `0x…270abe8c` | 同址 | UAT TLB invalidate / TTBAT |
| `0x…270ac844` | `0x…270ac9ec` | UAT unmap_data / state_guard_release |
| `0x…270ad7e0` | `0x…270adb34` | `sptm_uat_prepare_fw_unmap_begin` |
| `0x…270ae770` | `0x…270aec6c` | `sptm_uat_destroy_state` / map_table / unmap_table |
| `0x…270af72c` | `0x…270afdd0` | UAT bootstrap（加 verify 解析） |
| 无 | `0x…270b1120` 新 | UAT Dekker gate 助手（`UAT Dekker gate acquisition timed out` / `uat_dekker_gate_lock`） |
| `0x…270d37e8` | `0x…270d43ec` | `t8020dart_invalidate_tlb`（74→78 条，语义重写） |
| `0x…270e1584` | `0x…270e1c48` | HIB 断言集 |
| `0x…270e19cc` | `0x…270e20f4` | KTRR/exclave key（`key-sptm-ctrr` 等） |
| `0x…270e3c58`/`0x…270e3fb4` | 平移 | retype 家族本身没改（相似度 1.00） |

**`t8020dart_invalidate_tlb`（`0x270d37e8`，27.0.1，74 条）**：
- 检查 DART 状态类型字段（`ldrb [x0+#0x1511]; cmp #3`），必要时 panic；
- 读 `[x0,#0x14dc]` 状态计数、`[x0,#0x1460]` 掩码，构造 `x21 = 掩码 | (1<<x1)`、`x22 = x21>>32`；
- 循环每项调 `0xfffffff0270d0d04`（DART 寄存器写助手，带 `t8020dart_write_dart_reg` 字符串）三次：`w2=0x34, x3=x21`；`w2=0x20, w3=0x100000`；必要时 `w2=0x38, x3=x22`；
- 再循环调 `0xfffffff0270d0ad0`（`t8020dart_wait_tlb_op_ready`，带 `TLB still busy after %u` 字符串）等 TLB op ready。

**27.2 版本**：改为先写每项状态字段（`str w11/w10/w15,[x13,#imm]`），再每项单次调用；类型判断从 `#3` 换成 `#2`。即 TLBI 的触发序列与状态发布顺序被重构。

**注意（未定论）**：27.0.1 该函数末尾确实有 `t8020dart_wait_tlb_op_ready` 的等待循环 —— 所以「DART 路径 TLBI 完全不等待」是错的；待确认的是 `wait_tlb_op_ready` 是否等价于「失效完成」以及 27.2 重构改变了哪个顺序语义。

## 5. 候选攻击面（按优先级）

1. **T8020 DART 的 unmap/invalidate 路径**（最具体）：
   - A14 DT 有大量 `dart,t8020` 节点：dart-aop, dart-pmp, dart-sep, dart-sio, dart-rsm, dart-usb, dart-dcp, dart-disp0, dart-scaler, dart-jpeg0/h17p, dart-isp, dart-ave, dart-avd, dart-apcie0/1/2 等。
   - 27.2 专门重写了 `t8020dart_invalidate_tlb`；若 27.0.1 的 `write dart reg(w2=0x34/0x20/0x38)` + `wait_tlb_op_ready` 序列存在窗口，则可走「DART 旧映射 → DMA 写被重用的页（页表）→ 控制物理内存」。
   - 需要设备侧确认：从用户态可触达的 DART 客户端（scaler/jpeg/dcp/display 等）能拿到受控的 DMA 映射；DART 页表由 SPTM 托管（`SPTM_DISPATCH_TABLE_T8020_DART_XNU`）。
2. **UAT unmap / destroy 路径**：仅当 A14 上还有 UAT 客户端。`uat_instance->mode=0` 疑似表示 AGX 不走 UAT；UAT 是否被其它组件使用未定。
3. **SPTM 分发 API 参数校验审计**：XNU 侧 203 个 BL 调用点 → 173 个入口可达；27.2 的 key/hib 改动可作线索。
4. **16e 路线（GPU/UAT）**：在 A14 上已被静态证据否掉前置（mode=0、issue=0、AGX 不调 SPTM）——保留为对照，不再作为主路径。

## 6. 利用流程（假设 → 检查点；[D]）

> 目标是「用一次过期 DMA 写入把页表页写脏 → 拿到物理内存控制的 kernel 侧任意映射」。下列每步都带判定门，失败就停并回退。

**Stage 0 — 平台确认（应已完成）**
- 确认设备 iPhone13,1 / 24A446；确认 KRW 原语可用（KREAD/KWRITE 封装名自定）。
- 用 KRW 取 KASLR slide、physmap base、`vm_pages` 首物理页等结构（沿用 sptm-lab Terminus 的 `gVM` 结构布局：`pagesPtr`、`vm_page` stride 0x40 等）。

**Stage 1 — 选一个 DART 客户端并拿到受控映射**
- 目标：一块由用户态可控内容、经 `t8020` DART 映射到某设备（scaler/jpeg/dcp 一类）的物理页，且该设备具备 DMA 读写能力。
- 检查点 1a：确认该客户端在 A14 上有 DART `iommu-parent` 且映射走 `SPTM_DISPATCH_TABLE_T8020_DART_XNU`（从 DeviceTree + SPTM dispatch 名验证）。
- 检查点 1b：能通过该设备触发一次 DMA 读/写（设备侧行为可见变化）。

**Stage 2 — 制造「DART 映射还在、物理页已被复用」**
- 释放 CPU 侧对页的引用（如 `madvise`/`munmap` 或 IOSurface 释放），同时不拆 DART 映射（时序竞态/驱动路径）。
- 用 KRW 跟踪该物理页的 `vm_page` 状态（qs/wire/refcount）。
- 检查点 2a：物理页进入自由/可复用状态（qs=3/4 或等价）。
- 检查点 2b：该 PA 仍在 DART 的 TTE 中（用 KRW 读 DART 页表或保留可查的映射记录）。

**Stage 3 — 把该物理页抢成页表页**
- 做页表 churn：用 `mmap` 稀疏映射/`mprotect`/`munmap` 造成 XNU 分配叶级页表页，压低 free 内存、迫使分配落在目标 PA（sptm-lab Run 193 的 `PT_LANDED` 手法，靠内核读回确认 `entry0` 的 PTE 内容 = 已知值）。
- 检查点 3a：确认目标 PA 被分配为 `XNU_PAGE_TABLE`（页表）并出现有效 PTE。
- 检查点 3b：同一时刻该 PA 的 DART TTE 仍存在——否则回到 Stage 2。

**Stage 4 — 赢得 TLBI/回收竞态**
- 在 `t8020dart_invalidate_tlb` 的序列（`w2=0x34/0x20/0x38` 写 + `wait_tlb_op_ready`）期间，让设备 DMA 写目标 PA；
- 或对该 DART 触发 unmap/remap 使旧 TTE 在完成前被利用。
- 检查点 4a：`wait_tlb_op_ready` 前后窗口存在（先用不带 DMA 的读回判空窗；再上 DMA）。
- 检查点 4b：设备写落的 8 字节出现在目标页表页的某个 PTE 槽（通过 KRW 读回）。
- 这一步是已知的「最后硬骨头」位置；参考 sptm-lab 16e 的经验：GPU compute shader 迭代要 ≤500k，落点前先做自检（shader/设备侧可单独验证写入）。

**Stage 5 — 把 PTE 变成内核映射**
- 在页表页写一个指向受控物理页的合法 PTE（AP/nG/UXN 位按 27.0.1 的 PTE 格式），让一个用户 VA 指过去做 user R/W 证明；
- 再写指向内核物理页的 PTE 或改写内核页表（SPTM 保护的页表页被控制后的效果）→ 获得物理内存任意映射。
- 检查点 5a：user space 读写映射成功、KRW alias 校验物理页内容一致。
- 检查点 5b：内核物理页读写成功（如读内核 text 首字节、或改一个只读页）。

**Stage 6 — 持久化（独立于 SPTM 原语）**
- 取得内核侧任意物理映射后，持久化需要考虑：AP ticket/SSV、trustcache、以及是否允许修改 SPTM 保护的页表页之外的路径（例如加载未签名二进制需 AMFI/CoreTrust 侧配合）。
- 设计目标「重启后自动回归、输密码即回」→ 需要一条重启后由系统重新触发的安装/注入路径；这部分与 SPTM 原语是两条链路，另行推进。

## 7. 设备端验证清单（直接用 KRW）

1. `KREAD` 读 `0xfffffff00a9e1c04` 前后的 libsptm 区域，确认 stub/flag 字节 `0xfffffff007c535e8` 的实际值（判断走没走新版操作码）。
2. 读 `IODeviceTree:/arm-io/sgx` 的 `agx-address-space-mgmt-mode`（应缺/0）与各 `dart-*` 节点的 DART 类型（t8020）。
3. 从 `IORegistry` 或直接用 KRW 找 `AppleM2Scaler`/JPEG/DCP 类驱动的 IOMMU 映射入口，确认有用户可触发的 DART 映射。
4. 做一次 sptm-lab 式的 landing 实验的最小版（仅用无 A14 GPU 依赖的 DART 客户端）：分配→映射→释放→churn→KRW 读回 `entry0` 判定是否 `PT_LANDED`。
5. 若 4 成功，再做 Stage 4 的窗口实验。

## 8. 开放问题

- `uat_instance->mode=0` 的准确含义（A14 是否真的有 UAT 客户端）。
- `t8020dart_wait_tlb_op_ready` 是否等价「失效完成」；27.2 重构改的是顺序还是语义。
- 27.2 中 `sptm_uat_prepare_fw_unmap_begin`、`sptm_uat_destroy_state` 的改动是否也存在不依赖 UAT 客户端也能触达的路径。
- A14 上用户态可触达的 DART 客户端清单与最小触发。

## 9. 回到 16e 的对照

sptm-lab 在 16e（t8140/24A446）确认的是「GPU 映射页被重转为叶页表（PT_LANDED）」但没有赢得竞态（`userProof`/`ptWriteLanded` 全 0）；在 A14 上，因为 mode/issue 门控与 AGX 不调 SPTM，连「retype 触发 GMMU TLBI」这一环境都不成立。结论：**不要把 16e 的脚本原样搬过来；A14 的候选路径是 T8020 DART 的 TLBI/unmap 方向**。

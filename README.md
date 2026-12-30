# ios27-sptm-a14

A14 (iPhone 12 mini / iPhone13,1 / t8101) iOS 27.0.1 (24A446) SPTM 研究资料。

- `SPTM_A14_24A446_REPORT.md` — 静态分析报告 + 利用流程（Stage 0–6）
- `NOTES.md` — 过程笔记
- `fetch_ipsw_entry.py` / `fetch_sptm_t8101.py` — 远程 IPSW 单条目提取（HTTP Range + ZIP64）
- `chained_fixups_a17.py` — chained fixups 解析（来自 dunkeyyfong/ios27-sptm-agx-uat-race）
- `artifacts/` — t8101 SPTM / kernelcache 的元数据、DT 解析输出、DeviceTree 解压产物

状态：静态分析阶段，无端到端利用证明。

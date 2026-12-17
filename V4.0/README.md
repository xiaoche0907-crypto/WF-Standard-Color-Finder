# V4.0.0 审计交付索引

日期：2026-12-17  
分支：`develop/v4.0-accuracy`  
基线：V3.8.28 / `d044e14`

## 阅读顺序

1. `V4.0_BASELINE.md`：真实版本、固定快照、全品类/AW27 指标、逐品类基线。
2. `P0-02_ACCEPTANCE.md`：P0-02 首轮验收、未完成项与会话结论。
3. `P0-02_FINAL_VERIFICATION.md`：P0-02 最终工程验证（逐请求对比、Qt、27 只读、Golden 与工具）。
4. `P0-02_METRICS_REPORT.md`：统一指标报告（由 `源码/metrics.py` 生成）。
5. `V4.0_CODE_AUDIT.md`：P0/P1 源码问题、证据行号、影响与改造要求。
6. `V4.0_SECURITY_AUDIT.md`：内部信息与凭据风险、脱敏方案、历史清理授权事项。
7. `V4.0_GOLDEN_DATASET_SPEC.md`：独立人工标注规范、指标公式、验收门槛。
8. `HOLDOUT_FREEZE_REPORT.md`：150 开发集与 232 验收集冻结、实体组隔离与哈希。
9. `GOLDEN_LABEL_TOOL_GUIDE.md`：独立标注工具使用说明。
10. `V4_MATCHING_ENGINE_DESIGN.md`：P0-03 确定性匹配引擎设计，未切换生产。
11. `P0-03_IMPACT_AND_TESTS.md`：P0-03 受影响文件、接口与测试方案。
12. `V4.0_IMPLEMENTATION_PLAN.md`：受影响文件、改造顺序、里程碑与回滚。
13. `CATEGORY_ACCURACY_REPORT.md`：逐品类准确率与异常品类结论。
14. `MISS_REASON_LIST.md`：漏配原因分类与可执行清单。
15. `P0-02D_SPECIAL_ANALYSIS_SUMMARY.md`：云感绒、坑条、日本棉、牛仔四类专项索引。
16. `P0-02D_云感绒_162条错误返回.md`、`P0-02D_坑条_75条已有卡未召回.md`、
    `P0-02D_日本棉_168条缺code字段.md`、`P0-02D_牛仔_150条源数据缺口.md`。

## 数据文件

| 文件 | 内容 |
|---|---|
| `data/baseline_metrics_all.json` | 全品类指标、P50/P95、错误自动选中拆分 |
| `data/baseline_metrics_aw27.json` | AW27 指标 |
| `data/baseline_cases_all.csv` | 全品类逐请求结果，含 `request_id`、业务指纹、Top-K 命中 |
| `data/baseline_cases_aw27.csv` | AW27 逐请求结果 |
| `data/baseline_per_category_all.csv` | 全品类逐品类指标 |
| `data/baseline_per_category_aw27.csv` | AW27 逐品类指标 |
| `data/metrics_unified.json` | 统一指标唯一结果源（全品类 + AW27） |
| `data/metrics_unified.csv` | 统一指标扁平表 |
| `data/consistency_check.json` | JSON/CSV/逐品类一致性校验 |
| `data/report_consistency.json` | Markdown 关键值一致性校验 |
| `data/miss_reason_list.csv` | 6,944 条非正确请求，含 `request_id`、reason、action |
| `data/miss_reason_summary.csv` | 品类 × 原因汇总 |
| `data/special_yungan_cases.csv` | 云感绒 162 条错误返回 |
| `data/special_kongtiao_cases.csv` | 坑条 75 条已有卡未召回 |
| `data/special_rib_cases.csv` | 日本棉 210 条 code 为空 |
| `data/special_denim_cases.csv` | 牛仔 150 条无结果 |
| `data/timing_sample_all.json` | 全品类 P50/P95 抽样 |
| `data/timing_sample_aw27.json` | AW27 P50/P95 抽样 |
| `data/engine_v3828.jsonl` | 旧引擎逐请求候选快照，10,831 行 |
| `data/engine_current.jsonl` | 当前引擎逐请求候选快照，10,831 行 |
| `data/per_request_diff_all.csv` | 逐请求差异表；本轮仅表头 |
| `data/per_request_diff_summary.json` | 旧/当前引擎逐请求对照摘要 |
| `golden/golden_v1.csv` | 700 条待人工标注清单，全部 pending |
| `golden/golden_dev_150.csv` | 开发集 150 条，全部 pending |
| `golden/golden_holdout_232.csv` | 独立验收集 232 条，全部 pending、不参与调参 |
| `golden/golden_split_v1.json` | dev/holdout 实体组隔离与哈希 |
| `golden/label_tool.py` | 独立 Golden 人工标注工具 |
| `validation27/` | 27 年新品只读链路输出，未覆盖原审查库 |
| `golden/golden_history16_regression.csv` | 16 条历史错误永久回归，全部 pending |
| `golden/golden_v1_manifest.json` | Golden 哈希、分桶、dev/holdout |
| `golden/golden_v1_validation.json` | Golden 结构校验结果 |
| `entities/entities_min.json` | 最小厂家/面料实体 ID 与别名，不含完整知识库管理 |
| `audit/run_baseline.py` | 基线复现 |
| `audit/build_unified_metrics.py` | 统一指标与一致性校验 |
| `audit/build_metrics_report.py` | 生成统一指标 Markdown |
| `audit/build_miss_reason_list.py` | 重建漏配清单 |
| `audit/build_special_reports.py` | 生成四份专项分析 |
| `audit/validate_reports.py` | 校验 Markdown 关键值与统一指标一致 |
| `audit/time_sample.py` | 耗时抽样 |
| `baseline/v3.8.28_source_baseline_d044e14.zip` | 基线源码包 |

## 当前状态

- **可以确认**：V3.8.28 版本、安装包、固定快照、基线指标已冻结；
- **本轮已完成**：`request_id` 全链路、审查索引修复、统一 `metrics.py`、Golden 待标注结构、
  最小厂家/面料实体表、四份专项分析；
- **不能确认**：V4.0.0 准确率已提升；匹配算法未改，人工 Golden 尚未标注；
- **P0-01**：版本冻结基本完成，安全治理待人工授权；
- **P0-02**：P0-02A/B/C/D 主体完成，但人工标注未完成、最终回归未签字，**暂不关闭**；
- **P0-03/P0-04/P0-05**：P0-03 暂缓；P0-04 仅只读分析；P0-05 未开始且禁止发布。

## 下一步

P0-02 剩余工作是人工标注 700 条 Golden、独立验收集冻结与最终回归签字；
在此之前不得进入 P0-03 匹配引擎改造，也不得宣称准确率提升。

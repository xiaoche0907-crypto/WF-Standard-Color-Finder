# P0-02 验收报告（测量体系修复）

版本：V4.0.0 · P0-02  
基线：V3.8.28 / `d044e14`  
数据快照：`20261215_全品类审计`（测试表 1,423 条；下单请求 10,831 条；AW27 1,159 条）  
结论：**P0-02A/B/C/D 主体完成；P0-02 不关闭，V4.0.0 不发布。**
补充：本文件是首轮验收；逐请求对比、27 只读链路、dev150/holdout232 和标注工具见 `P0-02_FINAL_VERIFICATION.md`。

## 1. 本轮范围与边界

本轮只做测量体系，不改匹配算法：

- 不修改匹配评分、颜色规则、厂家守卫、自动勾选策略；
- 不重构 UI，不接入 Agent，不合并其他项目；
- 不修改 main，不推送包含企业内部数据的分支；
- 不打包发布正式安装包；
- 不修改钉钉测试表、共享盘原始数据。

本轮没有产生任何“准确率已提升”的结论。所有指标仍是 V3.8.28 旧口径基线，
只是口径、索引和可追溯性被固定下来。

## 2. P0-02A：请求追踪与审查索引

实现：

- `源码/request_ids.py`：`request_id` 由批次 ID + 业务指纹 + 同一请求重复序号生成；
- `business_fingerprint` 单独保存，用于业务去重；同一色单重复出现时，各请求有独立 `request_id`；
- `源码/core.py` 的 `Request` 增加 `request_id`、`business_fingerprint`、`request_batch_id`、
  `request_ordinal`、`request_index`、`snapshot_version`，候选结果仍携带原请求对象；
- `源码/app_qt_v2.py` 在 `do_search` 进入检索前分配 ID；
- `源码/review.py` 的审查事件写入 ID、业务指纹、批次字段，并按 `request_id` 去重；
- `源码/audit_index.py` 按 `request_id` 从全量结果中取审查结果，不再用筛选后的 `missing` 下标反查；
- `测试/27年新品审查.py` 取消 `enumerate(missing)` 错位写法，结果按 `request_id` 建索引。

验证：

- `测试/test_request_tracking.py` 6/6 通过：
  同批次稳定、重复色单独立 ID、业务指纹区分、匹配结果携带 ID、
  过滤后 missing 按 request_id 关联、review 重复请求独立落库；
- 审查索引错位回归覆盖“missing 只剩第二条”场景，按旧写法会取到第一条，新写法取第二条。

未验证：

- `测试/27年新品审查.py` 未重新跑钉钉网络全链路；
- `app_qt_v2.py` 的 `request_id` 运行期链路未在桌面 UI 实测。
因此只能确认代码和回归测试通过，不能宣称生产路径已端到端签字。

## 3. P0-02B：统一统计引擎

实现：

- 新增 `源码/metrics.py`，统一计算 Precision、Coverage、覆盖内 Recall、整体正确匹配率、
  Top-1/3/5 Recall、错误自动选中率、自动选中覆盖率、自动选中率、字段缺失请求数、
  旧口径无卡率、真实缺卡率、P50/P95；
- `V4.0/audit/build_unified_metrics.py` 从逐请求 CSV 重算，与旧 JSON/逐品类 CSV 比对，
  输出 `metrics_unified.json`、`metrics_unified.csv`、`consistency_check.json`；
- `V4.0/audit/build_metrics_report.py` 由同一结果生成 `P0-02_METRICS_REPORT.md`；
- `V4.0/audit/validate_reports.py` 校验 Markdown 关键值与统一 JSON 一致。

固定快照结果（与 V3.8.28 基线逐项一致）：

| 指标 | 全品类 | AW27 |
|---|---:|---:|
| 请求 | 10,831 | 1,159 |
| 旧口径有卡 | 4,652 | 635 |
| 返回 | 4,147 | 538 |
| 正确返回 | 3,887 | 517 |
| Precision | 93.73% | 96.10% |
| 覆盖内 Recall | 83.56% | 81.42% |
| Coverage | 42.95% | 54.79% |
| 整体正确匹配率 | 35.89% | 44.61% |
| 错误自动选中率 | 6.27% | 3.90% |
| 自动选中覆盖率 | 100% | 100% |
| P50 / P95 | 4.93 / 29.16 ms | 6.29 / 32.43 ms |

一致性：

- `consistency_check.json` 全品类/AW27 均 `ok=true`，`delta={}`，`cat_delta=0`；
- `report_consistency.json` 14 项 Markdown 关键值全部通过；
- 同一快照重复执行得到一致的非耗时统计结果。

必须保留的口径事实：

- `expected` 仍来自旧 `match_expected`，不是人工真值；
- `auto_selection_coverage=100%` 说明所有返回结果仍被自动勾选，这不是可靠性提升；
- `true_missing_count/true_missing_rate` 当前为 `null`，状态 `human_golden_required`；
  没有人工标注前，不得写“真实缺卡率”；
- 旧 `field_missing` reason 为 247 条；`field_missing_requests`（任意请求含缺失字段）为 667 条；
  两个分母不能混用。

## 4. P0-02C：Golden Dataset v1 与最小实体表

结构：

- `V4.0/golden/golden_v1_schema.json`：字段、状态、证据规则；
- `V4.0/golden/golden_v1.csv`：700 条唯一 `request_id`；
- `V4.0/golden/golden_history16_regression.csv`：16 条历史错误，独立永久回归；
- `V4.0/golden/golden_v1_manifest.json`：哈希、分桶、dev/holdout；
- `V4.0/golden/validate_golden.py`：结构校验。

分桶：

| 分桶 | 条数 |
|---|---:|
| 错误返回 | 260 |
| 历史正确匹配 | 150 |
| 已有卡未召回 | 100 |
| 旧口径无卡且无结果 | 100 |
| 复杂/边界 | 90 |
| **合计** | **700** |

当前状态：

- 全部 `expected_status=pending`、`review_status=pending`；
- `reviewer`、`expected_record_ids` 为空；
- 不含算法 top-1、`match_expected` 或旧报告结论；
- dev / holdout = 468 / 232；
- `golden_v1` SHA256 `313C167BDCE77D06B30D9948A8DE87484DE7AC806FC2868A24C0CBCBAFAA1EE3`；
- `golden_history16_regression` SHA256 `A4BEE6A0D2F6245482F2797E43C430F37899EDE0F1077F55158016833BAB1F1E`。

最小实体：

- `V4.0/entities/entities_min.json` 生成 129 个厂家实体、461 个厂家+面料编码实体；
- 仅用于审计、Golden 和人工阅读，不接入匹配规则，不自动放行跨厂家；
- 完整别名审核、跨厂家关系、知识库管理留到 V4.2。

验证：

- `validate_golden.py` `ok=true`，700 条、16 条历史、分桶 260/150/100/100/90、
  字段顺序、pending 状态、无算法字段均合法；
- 校验通过只代表结构合法，不代表已经有人工真值。

## 5. P0-02D：四份异常专项

| 专项 | 结论 | 边界 |
|---|---|---|
| 云感绒/包芯纱 162 条错误返回 | 162 条全部自动选中，候选数全部为 1，Top-1 颜色为空 156 条 | “单候选自动勾选”是核心风险证据，不是可靠证据 |
| 坑条 75 条已有卡未召回 | 品类 4 共 600 请求、76 有卡、仅 1 返回；75 条有卡未返回，字段完整 | 测试表品类 4 仍有 44 条记录，不能算真实缺卡 |
| 日本棉 168 条缺 code 字段 | 品类 6 1040 请求、235 有卡、163 返回、155 正确、8 错误；`field_missing` 168 条；code 为空 210 条 | 测试表品类 6 有 308 条记录；先补字段，不能把源数据缺失归咎于召回 |
| 牛仔 150 条源数据缺口 | 品类 10 150 请求、0 有卡、0 返回、150 无结果；测试表品类 10 记录 0 | 属于源数据缺口，不是算法召回率 |

对应文件：

- `P0-02D_云感绒_162条错误返回.md`
- `P0-02D_坑条_75条已有卡未召回.md`
- `P0-02D_日本棉_168条缺code字段.md`
- `P0-02D_牛仔_150条源数据缺口.md`
- `P0-02D_SPECIAL_ANALYSIS_SUMMARY.md`

## 6. 回归与未验证项

已通过：

- `run_baseline.py` 全品类/AW27 重跑，核心指标与修改前逐项一致；
- `build_unified_metrics.py` 全品类/AW27 `ok=true`；
- `validate_reports.py` 14 项全部通过；
- `validate_golden.py` `ok=true`；
- `test_request_tracking.py` 6/6；
- `test_metrics.py` 4/4；
- `源码/request_ids.py`、`audit_index.py`、`metrics.py`、`core.py`、`review.py`、
  `app_qt_v2.py`、`测试/27年新品审查.py` 编译通过。

未完成 / 不能宣称：

- `测试/27年新品审查.py` 未跑钉钉网络全链路；
- `app_qt_v2.py` 未做桌面 UI 端到端；
- 700 条 Golden 全部 pending，无人工真值、无复核人、无最终冻结；
- P0-02 尚未正式关闭；
- V4.0.0 尚未发布，且不得发布正式安装包。

## 7. 验收判定

| 验收项 | 判定 | 说明 |
|---|---|---|
| request_id 全链路可追踪 | 代码与测试通过 | 网络/UI 端到端未签字 |
| 审查索引错位回归测试 | 通过 | 覆盖过滤后 missing 场景 |
| Markdown/JSON/CSV 指标一致 | 通过 | 统一 metrics 与 14 项 Markdown 校验 |
| 相同快照重复执行一致 | 通过 | 非耗时统计一致 |
| Golden 支持人工审核及独立验收集 | 结构通过 | 700 条全部 pending，人工未开始 |
| 本轮匹配算法输出与 V3.8.28 一致 | 通过 | 未改评分/排序/守卫/自动勾选 |
| 未完成人工标注如实报告 | 通过 | 本文明确 pending |

**最终判定：P0-02 主体交付完成，但验收门槛未全部满足；P0-02 不关闭，V4.0.0 不发布。**

## 8. 下一步

1. 监工审核本报告、四份专项、Golden 待标注清单和代码差异；
2. 确认 Golden 标注人、复核人、裁决人和独立验收集冻结方式；
3. 完成 700 条人工标注后重新计算 Precision/Recall/Coverage/Top-K/错误自动选中率；
4. 只有独立验收集通过，才允许进入 P0-03 匹配引擎改造。

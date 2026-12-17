# P0-02 最终验证报告

状态：**工程项已补齐，P0-02 不自行关闭，等待监工签字。**
版本：V4.0.0 · 基线 V3.8.28 · 本地分支 `develop/v4.0-accuracy`
本轮不做：匹配算法调整、生产引擎切换、UI 重构、AI Agent、安装包发布。

## 1. 本轮完成项

| 任务 | 结果 | 证据 |
|---|---|---|
| 逐请求引擎行为对比 | 通过 | 旧/当前 JSONL 均 2,757,704 字节，SHA256 相同 `78CD...033F`，10,831 行，`diff_rows=0` |
| request_id 桌面端 E2E | 通过 | `test_qt_request_id.py`：两条重复色单得到两个 request_id，批次 ID 一致 |
| 真实 Qt 自动勾选 | 通过 | `test_qt_auto_selection.py` 4 个场景；单候选 100 分、多候选 top160 勾选；top120、空候选不勾选 |
| 27 年新品只读全链路 | 通过（功能验证） | 读取测试表 1,481 条、订单版本 672953、27 年下单色 1,183 条；输出重定向到 `V4.0/validation27` |
| 审查索引错位 | 已修复并有回归 | `audit_index` 与 27 脚本按 request_id 取结果；27 输出 `wrong.csv` 16 行均含 request_id |
| 指标分母 | 已拆分 | `auto_selection_coverage` 分母为返回候选数；`auto_selection_rate` 分母为全部请求数 |
| 统一统计口径 | 通过 | `build_unified_metrics.py` all/aw27 `ok=True`；Markdown/JSON/CSV 同源 |
| Golden 开发集 | 150 条已生成 | 143 个实体组，全部 pending |
| 独立验收集 | 232 条已冻结 | 203 个实体组，与 dev150 实体组重叠 0 |
| 标注工具 | 已完成 | 独立 PySide6，默认隐藏算法推荐，支持三种真值、真实 rid、审核人/理由、进度、CSV |
| P0-03 设计 | 已完成 | `V4_MATCHING_ENGINE_DESIGN.md`、`P0-03_IMPACT_AND_TESTS.md` |

## 2. 逐请求一致性

对比口径：同一 20261215 快照，分别用 V3.8.28 旧 `core.py` 与当前 `core.py` 输出全量候选。

```text
old_file_sha256     78CD59C52FF97655B70DEA99EFB3B444F2A37B8A96FEB0CE6C168C18E954033F
current_file_sha256 78CD59C52FF97655B70DEA99EFB3B444F2A37B8A96FEB0CE6C168C18E954033F
byte_identical      true
old_rows            10,831
current_rows        10,831
diff_rows           0
old_auto_selected   4,147
current_auto_selected 4,147
old_candidate_total 4,272
current_candidate_total 4,272
```

`per_request_diff_all.csv` 只有表头：请求顺序、品类、候选数量、候选 rid 顺序、候选分数、模拟自动勾选均无差异。该结论只证明固定快照行为一致，不等于准确率提升。

## 3. 27 年新品只读全链路

执行脚本：`V4.0/audit/run_27_readonly.py`。

- 输出目录重定向到 `V4.0/validation27`，不覆盖 `27新品对色核查/data/summary.json`。
- `review.ReviewStore` 临时改为 `V4.0/validation27/miss_review_validation.json`，未调用真实审查库 `miss_review.json`。
- 读取结果：测试表 **1,481** 条，订单版本 **672953**，27 年下单行 264，下单色 **1,183** 条。
- 匹配：旧口径精确命中 658，算法返回 581，正确 565，错误 16，无结果 602。
- 指标：Precision 97.25%，覆盖内 Recall 85.87%，旧口径召回 47.76%，整体正确率 47.76%，审查事件 618。
- 原 `27新品对色核查/data/summary.json` SHA256 保持 `3D8F08A55EFB50166B1BF570853F16ED2DFA64146D9CF1449D5C29F7D1540ECE`，未被覆盖。

关键修复：

- `测试/27年新品审查.py` 的 `wrong_fields` 原先缺少 `request_id`、`business_fingerprint`，导致 `csv.DictWriter` 崩溃；已补字段并成功输出 16 行错误记录。
- `wrong.csv` 的 16 行全部带 `request_id`；首个样本 `req-bd65b00115e4c642`。

**注意**：本次读取的是钉钉当前线上数据，测试表版本 72926、订单版本 672953，与固定快照的 20261215（测试表 70832、订单 667111、AW27 1,159 条）不是同一快照。因此 1,183 / 16 不能与基线 1,159 / 21 直接相减，也不作为 P0-02 回归指标；它只证明只读读取、request_id 贯穿、审查库隔离和输出链路可用。

## 4. 指标与分母

全品类固定快照：

| 指标 | 数值 | 分母 |
|---|---:|---|
| 请求数 | 10,831 | — |
| 旧口径有卡 | 4,652 | — |
| 返回请求 | 4,147 | — |
| 正确返回 | 3,887 | — |
| 错误返回 | 260 | 4,147 | 
| Precision | 93.73% | 4,147 |
| 覆盖内 Recall | 83.56% | 4,652 |
| Coverage | 42.95% | 10,831 |
| 整体正确率 | 35.89% | 10,831 |
| 错误自动选中率 | 6.27% | 4,147 自动选中 |
| 自动选中覆盖率 `auto_selection_coverage` | 100% | **4,147 返回候选** |
| 自动选中率 `auto_selection_rate` | 38.29% | **10,831 全部请求** |
| 错误自动选中数 | 260 | — |
| 其中无旧口径卡 | 258 | — |
| 其中已有卡但排错 | 2 | — |
| P50 / P95 | 4.93 / 29.16 ms | 300 条计时样本 |
| 真实缺卡率 | `null` | 需人工 Golden 真值 |

AW27 固定快照：1,159 请求、635 有卡、538 返回、517 正确、21 错误；Precision 96.10%，覆盖内 Recall 81.42%，Coverage 54.79%，整体 44.61%；错误自动选中率 3.90%（21/538）；`auto_selection_coverage=100%`（538/538），`auto_selection_rate=46.42%`（538/1,159）；P50/P95 6.29/32.43 ms。

漏配 6,944 条统一原因：

| 原因 | 全品类 |
|---|---:|
| `coverage_gap` | 5,677 |
| `recall_or_guard` | 763 |
| `false_return_no_expected` | 258 |
| `field_missing` | 244 |
| `rank_wrong` | 2 |

说明：`field_missing_requests=667` 统计的是“只要含缺失字段就计数”；`field_missing=244` 是“无旧口径卡且原因归为字段缺失”的主原因计数，两者分母不同，不能混用。`false_return_no_expected=258` 是错误返回的主原因，同时也是 260 条错误自动选中中的 258 条来源。

## 5. Golden Dataset 与标注工具

- `golden_dev_150.csv`：150 条，143 实体组，SHA256 `83C2BE1B4482CEA99028FB3E5FA538618D330A946E1AA7E228D0F06D1ADC3A64`。
- `golden_holdout_232.csv`：232 条，203 实体组，SHA256 `AB88D73EC6D69E0BFE5490763F5A5DB84BD3D925AB16B01E522240FA7C7FBF25`。
- 实体组键：`manufacturer_id + fabric_id + standard_color_code`；dev/holdout 实体组重叠 **0**。
- 旧 232 条哈希切分存在 62 个实体组跨集合；本轮已按实体组重新隔离并冻结。
- 开发集批次：16 历史错误 + 40 云感绒/包芯纱 + 30 坑条未召回 + 30 正确匹配 + 34 边界。
- 全部标注仍为 `pending`，没有伪造人工标签。
- 标注工具 `V4.0/golden/label_tool.py` 已离屏启动、保存和 CSV 导出验证；默认不展示算法排名/分数/自动勾选结论。

## 6. P0-03 设计结论

- 采用确定性多阶段引擎：解析 → 实体归一 → 三路召回 → 硬证据守卫 → 合格候选排序 → 自动勾选决策 → 诊断。
- 精确层、已审核别名层、相似候选层相互独立。
- 删除“单候选自动勾选”：候选数量不是可靠性证据。
- 自动勾选仅允许精确层或已审核别名层；相似、同码异色、跨厂家、面料冲突、花型冲突、来源不可靠、字段缺失全部禁止自动。
- 评分只在通过硬守卫后排序，不得覆盖冲突。
- 设计文档与 P0-03 受影响文件、接口、测试方案已提交；本轮未写生产引擎、未切换 `mode=v2`。

## 7. 当前风险与未决事项

1. **P0-02 不关闭**：本报告只证明工程项已补齐；人工标注、holdout 签字和监工验收尚未完成。
2. **27 线上数据与固定快照不同**：1,183 条 / 16 错误只作为只读链路验证，不作为回归指标；后续应固定使用 20261215 快照做回归。
3. **Golden 真值未完成**：150 条 dev 与 232 条 holdout 均为 pending；未完成前不得宣称准确率提升，也不得把算法输出当人工真值。
4. **20 条坑条样本来自全量基线补足**：不在原 `golden_v1` 700 条内，已保持相同字段结构，仍需人工审核。
5. **安全治理仍阻断**：仓库私有化、历史重写、强制推送、凭据删除/轮换未获授权。
6. **P0-03 未实施**：设计文档不等于代码；`mode=legacy` 仍是默认。
7. **P0-05 未开始**：不发布安装包，不推送公开仓库。

## 8. 验证命令与结果

```text
python 测试\test_request_tracking.py      -> 6/6 OK
python 测试\test_metrics.py               -> 4/4 OK
python 测试\test_qt_auto_selection.py     -> 4 场景通过
python 测试\test_qt_request_id.py         -> request_id E2E 通过
python V4.0\audit\build_unified_metrics.py -> all/aw27 ok=True
python V4.0\audit\validate_reports.py      -> validate ok
python V4.0\audit\run_27_readonly.py       -> 只读链路完成
python V4.0\golden\build_dev_holdout.py    -> dev150/holdout232，重叠 0
```

**结论**：P0-02 的工程测量、请求追踪、Qt 行为验证、27 只读链路、Golden 隔离和 P0-03 设计已补齐；但 P0-02 仍未关闭，V4.0.0 不允许发布，等待监工审核人工标注与独立验收集后再决定 P0-03 准入。

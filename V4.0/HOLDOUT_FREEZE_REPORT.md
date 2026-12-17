# Golden 独立验收集冻结报告

状态：**工程冻结，待监工签字；本报告不等于人工真值已完成。**
冻结版本：`P0-02C-dev150-holdout232`
生成时间：2026-12-18
数据源：`V4.0/golden/golden_v1.csv`、`V4.0/golden/golden_history16_regression.csv`、`V4.0/data/baseline_cases_all.csv`

## 1. 冻结结果

| 项目 | 结果 |
|---|---|
| 开发集 | 150 条，`V4.0/golden/golden_dev_150.csv` |
| 独立验收集 | 232 条，`V4.0/golden/golden_holdout_232.csv` |
| 开发集实体组 | 143 组 |
| 验收集实体组 | 203 组 |
| 开发集/验收集实体组重叠 | **0** |
| 实体组键 | `manufacturer_id + fabric_id + standard_color_code` |
| 标注状态 | 全部 `pending`，无伪造人工标签 |

文件哈希：

```text
dev150     SHA256 83C2BE1B4482CEA99028FB3E5FA538618D330A946E1AA7E228D0F06D1ADC3A64
holdout232 SHA256 AB88D73EC6D69E0BFE5490763F5A5DB84BD3D925AB16B01E522240FA7C7FBF25
```

## 2. 开发集 150 条构成

| 批次 | 数量 | 选取规则 |
|---|---:|---|
| 历史错误回归 | 16 | `golden_history16_regression.csv` 全量；同一实体组允许多条历史错误一起进入 dev |
| 云感绒/包芯纱错误自动选中 | 40 | 品类 7，`error_return_260` |
| 坑条有卡未召回 | 30 | 品类 4，`expected_n>0` 且未正确返回；10 条来自 golden，20 条来自全量基线补足 |
| 正确匹配对照 | 30 | `correct_match_150` |
| 复杂/边界案例 | 34 | `complex_boundary_90` |

开发集选择分桶（保留原 golden 桶标签，便于追溯）：

| 原桶 | 数量 |
|---|---:|
| `history16_regression` | 16 |
| `error_return_260` | 40 |
| `correct_match_150` | 30 |
| `complex_boundary_90` | 35 |
| `expected_not_recalled_100` | 9 |
| `kongtiao_miss`（全量基线补足） | 20 |

坑条批次中有 9 条来自原 `expected_not_recalled_100` 桶，另 20 条为全量基线补足，因此原桶合计与批次合计不完全对应；批次口径以“坑条未召回 = 30”为准。

## 3. 验收集 232 条构成

| 原桶 | 数量 |
|---|---:|
| `correct_match_150` | 46 |
| `expected_not_recalled_100` | 54 |
| `error_return_260` | 44 |
| `true_missing_100` | 58 |
| `complex_boundary_90` | 30 |

验收集只从 `golden_v1` 的 700 条中选取；开发集已选中的实体组全部排除。旧版 232 条哈希切分存在 **62 个实体组跨 dev/holdout**，本次冻结已修正为 0。

## 4. 使用规则

1. 开发集只用于规则迭代、人工标注和 shadow 差异分析。
2. 验收集 232 条在 P0-03 规则冻结前不得用于逐条调试。
3. 验收集只在 P0-05 独立验收时运行一次；运行后记录环境、快照版本、哈希和指标。
4. 不得把旧 `match_expected`、算法 top1、算法自动勾选结论写进人工标签。
5. 无法确认的样本必须保留 `pending`，不得强行判为有卡或无卡。
6. 标注完成后，按同一实体组不得跨集合的规则再次复核；若发现泄漏，重新冻结并记录新哈希。

## 5. 当前限制

- 全部 150 + 232 条仍是 `pending`，尚无人工真值。
- 20 条坑条样本来自全量基线补足，不在原 `golden_v1` 700 条内；已按相同字段结构写入开发集，待人工审核。
- 本报告只证明集合已按实体组隔离并记录哈希，不证明准确率提升。
- 独立验收集尚未签字；在监工签字前，不得作为发布依据。

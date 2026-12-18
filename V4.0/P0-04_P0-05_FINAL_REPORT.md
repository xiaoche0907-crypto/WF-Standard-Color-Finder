# WF V4.0.0 · P0-04 / P0-05 联合收尾报告

生成时间：2026-12-18  
开发起点：`9ffaf77`  
当前 HEAD：`74df47e`（P0-04 数据与报告提交）  
生产状态：**仍为 legacy 引擎；未切换、未打包、未推送、未接入 AI。**

> 本报告只记录工程与旧口径对照结果。Golden dev150 / holdout232 仍为 `pending`，没有人工真值，因此不宣称 Precision / Recall 已达标。

---

## 1. 本轮做了什么

1. 新增 `color_missing_identity_candidate` 证据状态：厂家、面料、款号、标准色号、花型、来源全部精确，只有记录颜色为空时，进入“唯一身份待人工确认队列”。
2. 新增 L5 补偿决策：唯一身份 + 颜色缺失时默认**只提案、不自动**；只有显式配置 `allow_color_missing_identity_auto=True` 才进入模拟。
3. 对 3,559 条旧口径判对但未自动记录按“请求状态 / 证据组合 / 厂家”聚合，生成可抽样复核的分组表。
4. 明确 17 条旧判错仍自动与 36 条旧口径冲突的重叠关系：**36 包含 17，并集 36，不能相加为 53**。
5. 对 16 条历史错误种子在新引擎上回归：16/16 找到，**0 条自动**；其中 1 条进入颜色缺失待确认队列，其余被同码异色/面料/厂家/标准色号冲突拦截。
6. 对日本棉 210 条做“源数据缺失 vs 解析缺失”诊断；对牛仔 150 条输出真实缺口清单。

---

## 2. 全量结果（默认配置，补偿关闭）

固定快照：10,831 请求；测试记录 1,423；测试版本 70832；订单版本 667111。

| 指标 | V3.8.28 旧基线 | V4 默认 |
|---|---:|---:|
| 返回候选请求 | 4,147 | 10,434 |
| 候选覆盖率 | 38.29% | **96.34%** |
| 自动选中 | 3,887 | **364** |
| 自动率（全部请求） | 38.29% | **3.36%** |
| 自动 / 返回候选 | 100% | **3.49%** |
| 旧口径判对保留自动 | 3,887 / 3,887 | **328 / 3,887（8.44%）** |
| 旧口径判对未自动 | 0 | **3,559** |
| 旧口径错误自动拦截 | — | **243 / 260** |
| 旧口径判错仍自动 | — | **17** |
| 相似候选自动 | 存在 | **0** |
| 明确字段冲突自动 | 存在 | **0** |
| P50 / P95 | 4.93 / 29.16ms | **11.86 / 21.71ms** |

默认状态中新增了 1,704 条 `color_missing_identity_candidate` 和 466 条 `ambiguous_color_missing_identity`；它们**不计入自动**。自动总数仍为 364，说明本轮没有为了降低人工复核而直接放宽生产自动。

---

## 3. 3,559 条过度拒绝怎么归类

按请求状态：

| 状态 | 数量 |
|---|---:|
| `color_missing_identity_candidate` | 1,478 |
| `similar_candidate` | 525 |
| `std_code_conflict` | 520 |
| `ambiguous_color_missing_identity` | 458 |
| `single_candidate_insufficient` | 204 |
| `code_conflict` | 145 |
| `manufacturer_conflict` | 130 |
| `pattern_conflict` | 78 |
| `ambiguous_exact` | 14 |
| `fabric_conflict` | 6 |
| `same_code_diff_color` | 1 |

最大的三个实体组：

| 数量 | 状态 | 证据组合 | 厂家 |
|---:|---|---|---|
| 749 | `color_missing_identity_candidate` | 厂家/面料/款号/标准色号 exact，颜色 missing | 宏兴布行 |
| 334 | `color_missing_identity_candidate` | 同上 | 盛氏布行 |
| 264 | `ambiguous_color_missing_identity` | 同上，但存在同身份重复卡 | 宏兴布行 |
| 172 | `similar_candidate` | 身份 exact，颜色 similar | 盛氏布行 |
| 135 | `std_code_conflict` | 标准色号 conflict，颜色 similar | 宏兴布行 |
| 133 | `single_candidate_insufficient` | 款号 missing，颜色 missing | 瑞利纺织 |
| 123 | `code_conflict` | 款号 conflict，颜色 missing | 瑞利纺织 |
| 111 | `std_code_conflict` | 标准色号 conflict，颜色 missing | 瑞利纺织 |
| 100 | `color_missing_identity_candidate` | 身份 exact，颜色 missing | 瑞利纺织 |
| 92 | `color_missing_identity_candidate` | 身份 exact，颜色 missing | 汇利毛纱 |
| 89 | `ambiguous_color_missing_identity` | 身份 exact，颜色 missing，重复卡 | 盛氏布行 |
| 86 | `std_code_conflict` | 标准色号 conflict，颜色 similar | 瑞利纺织 |
| 77 | `similar_candidate` | 身份 exact，颜色 similar | 瑞利纺织 |
| 61 | `manufacturer_conflict` | 厂家 conflict，颜色 missing | 宏兴布行 |
| 59 | `similar_candidate` | 款号 missing，颜色 missing | 瑞利纺织 |

完整 114 组在 `p0_04_overrejection_groups.csv`。这不是“3,559 条都该恢复自动”；它把颜色缺失、相似颜色、同码异色、款号缺失、厂家冲突分开，避免用统一阈值误放行。

---

## 4. 颜色缺失补偿：已实现，但默认不自动

### 4.1 规则

只有同时满足以下条件，才进入 `color_missing_identity_candidate`：

- 厂家 exact
- 面料 exact 或已审核别名
- 款号 exact
- 标准色号 exact
- 花型 exact
- 来源 reliable（测试表 + 标准卡 + 有图片）
- 颜色为空
- 无 `color_missing` 之外的冲突

如果同一身份存在多张候选卡，标为 `ambiguous_color_missing_identity`，不进入唯一队列。

### 4.2 提案规模

| 项目 | 数量 |
|---|---:|
| 颜色缺失 + 实体完整提案 | 2,172 |
| 唯一身份（可进入人工确认） | **1,706** |
| 同身份重复卡（歧义） | 466 |
| 提案中旧口径判对 | 1,938 |
| 提案中旧口径自动判错 | 9 |
| 提案中旧口径无 expected | 225 |

> 默认引擎状态中 `color_missing_identity_candidate` 是 1,704，提案表按候选证据统计是 1,706。差额 2 条请求同时已有 exact 自动选择，提案表保留候选身份，但模拟时不会重复计数。

`p0_04_color_missing_compensation_proposals.csv` 保留 `review_decision`、`reviewer`、`review_reason` 空列，供人工逐条确认；**没有任何一条被写成自动正确**。

### 4.3 模拟结果（不是验收成绩）

显式开启 `allow_color_missing_identity_auto=True` 后：

| 指标 | 模拟值 |
|---|---:|
| 自动选中 | 2,068 |
| 自动率 | 19.09% |
| 旧口径判对自动 | 1,806 |
| 旧口径判错自动 | 262 |
| 旧口径判错仍自动 | 25 |
| 旧口径判对未自动 | 2,081 |

这组数字说明：补偿能把自动率从 3.36% 提到 19.09%，但旧口径中仍有 262 条“判错”自动，其中包含 225 条本来就没有 expected 的样本。**在没有人工真值前，不能把这 1,704 条当成生产可用自动匹配。**

---

## 5. 17 条与 36 条的重叠

| 项目 | 数量 |
|---|---:|
| 17 条旧判错仍自动 | 17 |
| 36 条旧口径冲突自动 | 36 |
| 交集 | **17** |
| 并集 | **36** |
| 仅属于 36 | 19 |

结论：36 是 17 的超集。正确表述是“36 条中含 17 条旧判错仍自动，另有 19 条旧未自动但旧口径判错”；**不能把 17 和 36 相加成 53**。
明细在 `p0_04_high_risk_overlap.csv` / `.json` 和 `p0_04_high_risk_review.csv`。

---

## 6. 历史 16 条错误种子

- 16/16 在快照中找到；
- **0 条自动选中**；
- 9 条 `same_code_diff_color`、3 条 `fabric_conflict`、2 条 `std_code_conflict`、1 条 `manufacturer_conflict`、1 条 `color_missing_identity_candidate`（仅待确认，不自动）。

这证明 16 条旧错误输出没有被新引擎重复自动放行；但它不等于这 16 条请求已经有正确标准卡，仍需人工确认。

---

## 7. 四类专项收尾

### 云感绒 / 包芯纱 162 条

- 返回候选 162；
- 1 条 exact 自动：`req-6a6abbc2492c5541` → `bwg5Bdyc71`（天壹，2/28S 高弹包芯纱，9203，米杏）；
- 147 条标准色号冲突、11 条厂家冲突、2 条颜色缺失待确认、1 条相似；
- 不把“精确候选”当作“已确认正确卡”，仍需人工确认该条 exact 与 2 条待确认。

### 坑条 75 条

- 75 条均召回候选；
- 75 条中存在“标准色号 exact 且同厂家”的候选；
- 57 条同码异色、16 条面料名冲突、2 条标准色号冲突；
- 0 条自动。候选召回不等于正确召回；75 条仍需人工验证候选是否对应正确标准卡。

### 日本棉 210 条

诊断结果：

| 分类 | 数量 |
|---|---:|
| 同厂家无测试卡 | **182** |
| 同厂家有卡但没有该 code | **25** |
| 同 code 存在但缺标准色号 | **3** |

请求侧 `code` 字段 210/210 为空；`core.Request` 能从 raw 重建面料组合串，但标准色号仍为空。主因是测试表/源数据覆盖不足，不是解析器把已有字段丢掉。明细在 `p0_04_rib_diagnosis.csv`。

### 牛仔 150 条

- 143 条 `coverage_gap`；
- 7 条有候选但面料冲突；
- 0 条自动；
- 未用其他面料图片替代，未虚构标准色卡；
- 143 条缺口清单在 `p0_04_denim_gap.csv`，不阻塞其他品类收尾。

---

## 8. 生产接入与发布状态

- `源码/app_qt_v2.py` 仍使用 legacy `core.match_requests`；
- 现有 Qt 自动勾选仍按分数 `>=100` 与同码异色判断，不是新引擎的 L5 决策；
- 新引擎没有接入生产 UI，没有做真实 Qt 端到端切换；
- 安装包未制作，未推送，Git 安全治理仍阻断。

生产接入方案见 `P0-05_PRODUCTION_INTEGRATION_PLAN.md`；发布检查见 `P0-05_RELEASE_CHECKLIST.md`。

---

## 9. 仍然阻塞最终验收的事项

1. **Golden dev150 / holdout232 仍全部 pending**：没有人工真值，Precision / Recall / 正确自动率 / 人工核对比例无法正式计算。
2. **2,172 条补偿提案未人工确认**：默认不自动；不能拿旧 `match_expected` 批量认定正确。
3. **17 / 36 条高风险样本未独立复核**：复核表已生成，结论为空。
4. **日本棉 182 条同厂家无卡、25 条无该 code**：属于源数据覆盖缺口，不能靠算法补卡。
5. **真实 Qt 端到端未做**：需在最小化接入后，用现有界面验证自动勾选、候选显示、原图下载、批量复制与回滚。
6. **安全治理未完成**：仓库私有化、Git 历史重写、强制推送、凭据删除/轮换均需所有者授权。

---

## 10. 结论

P0-04 的工程结论是：**过度拒绝已经被拆成可解释的证据类型，颜色缺失补偿规则已实现但默认关闭；生产自动率仍为 3.36%，没有用“全部拒绝”或“批量放行”制造好看的数字。**

P0-05 尚不具备验收条件：人工真值、高风险复核、真实 Qt E2E 和安全治理四项未完成。下一步应按 `P0-05_PRODUCTION_INTEGRATION_PLAN.md` 做最小化接入，并在人工确认 1,706 条唯一身份提案之前，保持 `allow_color_missing_identity_auto=False`。

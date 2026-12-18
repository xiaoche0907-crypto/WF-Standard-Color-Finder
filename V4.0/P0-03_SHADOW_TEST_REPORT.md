# WF V4.0.0 · P0-03 离线匹配引擎与 Shadow Testing 报告

生成时间：2026-12-18  
开发起点：本地 `9a60cc8`（`develop/v4.0-accuracy`）  
状态：P0-03 离线实现完成，**未切换生产引擎、未发布安装包、未接入 AI**。  
结论口径：本报告只报告可复核的工程结果，不宣称准确率已经提升。

---

## 1. 本轮结论

1. 已新增独立 `V4.0/matching/` 包，生产 `源码/core.py` 的 `match_requests` 没有被替换。
2. 已实现六层判定链：请求解析 → 实体归一 → 候选召回 → 硬证据判定 → 排序 → 自动勾选 → 诊断证据。
3. 已取消“只有一个候选就自动勾选”。自动勾选只允许 `exact_match` / `approved_alias_match`，且必须通过厂家、面料、产品/款号、标准色号、颜色、花型、来源的硬守卫。
4. 已把自动勾选决策拆成独立模块 `V4.0/matching/auto_select.py`，评分只用于通过守卫后的排序，不能绕过硬冲突。
5. 固定快照全量 10,831 条已跑完 Shadow Testing，耗时 157.92 秒，P50/P95 约 13.37/22.13 ms。
6. 自动选中 364 条，全部为 `exact_match`；相似候选、单候选证据不足、同码异色、厂家/面料/色号/花型冲突、来源不可靠均未自动。
7. 旧口径的 260 条“错误自动选中”中，243 条被新引擎拦截；剩余 17 条全部具备完整 exact 证据链，属于旧审计口径与当前证据不一致，必须交人工确认，不能直接宣布为零错误。
8. 自动率从旧版 38.29% 降到 3.36% 是本轮最大的产品代价；是否可接受必须由 P0-05 的人工全量验收判断，不能仅凭本报告下结论。

---

## 2. 代码与模块

| 模块 | 作用 | 状态 |
|---|---|---|
| `V4.0/matching/model.py` | `Evidence`、`CandidateDecision`、`RequestDecision` | 新增 |
| `V4.0/matching/record_view.py` | 一次性预计算记录字段，避免逐请求重复解析 | 新增 |
| `V4.0/matching/entities.py` | 最小厂家/面料实体解析与缓存 | 新增 |
| `V4.0/matching/recall.py` | 按类别分池，多路召回并保留诊断候选 | 新增 |
| `V4.0/matching/evidence.py` | 逐项硬证据与冲突判定 | 新增 |
| `V4.0/matching/auto_select.py` | L5 自动勾选决策，取消单候选自动 | 新增 |
| `V4.0/matching/engine.py` | 主入口 `evaluate_request` / `evaluate_requests` | 新增 |
| `V4.0/audit/run_shadow_v2.py` | 固定快照 Shadow Testing 执行器 | 新增 |
| `V4.0/audit/analyze_shadow_v2.py` | 自动率分母、旧口径对照、差异清单 | 新增 |
| `V4.0/entities/approved_aliases.json` | 人工已审核别名表，当前为空 | 新增 |
| `V4.0/tests/test_matching_engine.py` | 12 条离线单元测试 | 新增 |

关键规则：

- 颜色精确只接受字面一致，允许“浅蓝/浅蓝色”这类统一后缀；`粉咖` 与 `粉棕` 不再因为相似度 100 就当 exact。
- 标准色号精确不再使用 `core._seq_forms` 去掉首尾字母的宽松形式；`34A` 与 `34`、`A9547` 与 `9547` 不能互相冒充。只保留 `E601` / `601` 这一种书写差异。
- 记录颜色为空时，不再用备注或文件名猜出的颜色当作 exact 证据。
- 多个 exact 候选同时存在时标为 `ambiguous_exact`，不自动。
- 自动勾选不读取图片、不联网、不调用大模型。

---

## 3. 固定快照与可复核哈希

| 文件 | 字节 | SHA256 |
|---|---:|---|
| `26新品对色核查\20261215_全品类审计\data\test_records.json` | 774,727 | `AE3699C75299C08DE6420548AF31EE607E81C61070DCF692602F7E9C08F28561` |
| `...\order_requests.json` | 6,149,862 | `B255D79BEFA18BB78C222B567DC7FD3A96F31790DA8D0AA19CB46F941B069346` |
| `V4.0\data\baseline_cases_all.csv` | 4,429,775 | `1F8ABF4D5D165C054AB15D1D2117CE936C0666CC324F44143EC0916AF969676F` |
| `V4.0\data\shadow_v2_decisions_all.jsonl` | 133,332,089 | `1D0D576A22470171532E83780856EB4AE896D23DE6E059D14993588582444FD7` |
| `V4.0\data\shadow_v2_cases_all.csv` | 4,432,584 | `E0B056FC8BAEC1662A78410BF3B3317F3BAEE7F6EEC3135FCF221ECB7B4B3AB2` |
| `V4.0\data\shadow_v2_metrics_all.json` | 1,310 | `D4666B838A4016966FD7814390B5DFF2BF229737E33AF4931DE2745189168A10` |
| `V4.0\data\shadow_v2_analysis.json` | 3,106 | `F418B718BF30CE25519BD2B6EC6A1695C1836D016A03E9723429810F10DEC61D` |

快照规模：测试记录 1,423 条，订单请求 10,831 条；AW27 子集仍保留在旧基线中，本轮全量报告不混算 27 线上数据。

---

## 4. 全量 Shadow Testing 结果

### 4.1 状态分布

| 状态 | 数量 | 含义 |
|---|---:|---|
| `exact_match` | 364 | 完整 exact 证据链，自动选中 |
| `approved_alias_match` | 0 | 人工别名表为空，未产生 |
| `ambiguous_exact` | 14 | 多个 exact 候选，拒绝自动 |
| `similar_candidate` | 1,303 | 存在相似颜色/证据，仅展示 |
| `single_candidate_insufficient` | 1,511 | 单候选但证据不足，拒绝自动 |
| `std_code_conflict` | 2,977 | 标准色号冲突 |
| `same_code_diff_color` | 1,072 | 同码异色 |
| `manufacturer_conflict` | 2,079 | 厂家冲突 |
| `fabric_conflict` | 644 | 面料/款号冲突 |
| `code_conflict` | 379 | 产品款号冲突 |
| `pattern_conflict` | 91 | 花型冲突 |
| `no_card` | 254 | 有记录池但无任何候选 |
| `coverage_gap` | 143 | 品类记录池为空 |
| **合计** | **10,831** | |

### 4.2 自动勾选分母

| 指标 | 数值 | 分母 |
|---|---:|---|
| 返回候选请求 | 10,434 | 全部 10,831 |
| 自动选中 | 364 | 全部 10,831 |
| `auto_selection_coverage` | **3.49%** | 364 / 10,434 返回候选请求 |
| `auto_selection_rate` | **3.36%** | 364 / 10,831 全部请求 |

这两个分母必须分开报告。旧版 `auto_selection_coverage=100%` 是“返回候选的请求中 100% 被自动选中”，不能当作“全部请求自动化率”。

### 4.3 时延

| 指标 | 数值 |
|---|---:|
| 全量总耗时 | 157.92 秒 |
| 平均 | 14.58 ms/请求 |
| P50 | 13.37 ms |
| P95 | 22.13 ms |
| P99 | 27.45 ms |

这是 Python 离线审计环境的结果，不是桌面端最终交互时延；生产端尚未接入。

---

## 5. 旧口径对照：只能当代理，不能当人工真值

旧 V3.8.28 的 `match_expected` 本身存在“无 expected 即判错”的口径问题。本轮出现大量“旧口径判错、但记录字段完整 exact”的情况，因此下面全部标为 **proxy**。

| 对照项 | 数量 | 说明 |
|---|---:|---|
| 旧自动选中且旧判错 | 260 | 旧审计口径的“错误自动选中” |
| 新引擎拦截其中 | 243 | 不再自动 |
| 仍自动 | 17 | 全部为 exact 证据链；见 `shadow_v2_old_wrong_still_auto.csv` |
| 旧自动选中且旧判对 | 3,887 | |
| 新引擎仍自动其中 | 328 | 全部 `selected_rid == old_top1_rid` |
| 旧判对但新引擎不自动 | 3,559 | 主要因颜色缺失、相似颜色、标准色号冲突等被降级为展示 |
| 旧无结果请求 | 6,684 | |
| 新引擎返回候选 | 6,287 | 旧无结果中出现候选，占 94.1% |
| 新引擎自动选中中旧判对 | 328 | proxy precision 328/364 = 90.1% |
| 新引擎自动选中中旧判错 | 36 | 其中 17 条为旧“自动选中且判错”，19 条为旧“未自动但判错” |

**必须明确：**

- 不能把 90.1% 当作真实 precision；旧 expected 不是人工真值。
- 17 条“旧判错仍自动”的记录，当前证据链为厂家、面料、产品/款号、标准色号、颜色、花型、来源全部 exact。它们不是“单候选自动”或“高分绕过”，而是旧审计没有 expected 记录造成的口径冲突。是否真错，必须由人工查原始色库后确认。
- 36 条旧口径冲突全部导出到 `V4.0/data/shadow_v2_legacy_conflicts.csv`，不得用“旧版说错”直接判死刑，也不得直接当作“新增正确”。
- 本轮不宣称 precision 或 recall 提升；真实指标等 Golden dev150/holdout232 的人工标注。

---

## 6. 四类专项结果

### 6.1 云感绒 / 包芯纱（162 条）

| 指标 | 结果 |
|---|---:|
| 样本 | 162 |
| 返回候选 | 162 |
| 旧 top1 被新候选包含 | 162 / 162 |
| 标准色号 exact 且同厂家 | 151 |
| 自动选中 | 1 |
| 状态 | `std_code_conflict=147`、`manufacturer_conflict=11`、`similar_candidate=3`、`exact_match=1` |

结论：召回没有丢旧 top1；147 条仍被标准色号硬冲突拦住，符合“同码/异码不能猜”的要求。唯一 1 条自动是 `req-6a6abbc2492c5541`，厂家、面料、色号、颜色全部 exact；旧口径把它归为 `coverage_gap` 判错，属于口径冲突，需人工复核，不能直接算“错误放行”。

### 6.2 坑条（75 条）

| 指标 | 结果 |
|---|---:|
| 样本 | 75 |
| 返回候选 | 75 |
| 标准色号 exact 且同厂家 | 75 / 75 |
| 自动选中 | 0 |
| 状态 | `same_code_diff_color=57`、`fabric_conflict=16`、`std_code_conflict=2` |

结论：75 条全部能把“已有标准色号卡”拉回候选池，说明召回链路已恢复；但 57 条同码异色、16 条面料名冲突，不能自动。典型 `req-01589a9b5300ce28` 的候选 `2KKQA4howA` 标准色号 27 命中，但记录面料 `V2940` 与请求 `V3118` 冲突，因此只做诊断展示。

### 6.3 日本棉（本轮全量样本 210 条）

| 指标 | 结果 |
|---|---:|
| 样本 | 210 |
| `code` 字段缺失 | 210 / 210 |
| 返回候选 | 210 |
| 自动选中 | 0 |
| 状态 | `manufacturer_conflict=199`、`std_code_conflict=7`、`same_code_diff_color=3`、`similar_candidate=1` |

说明：上一轮 P0-02D 的 168 条是旧置信口径样本；本轮脚本按日本棉条件取到 210 条，不能把 168 与 210 混算。`code` 缺失是请求侧源数据缺失，不是解析器丢字段；在缺少产品款号时，厂家又冲突，新引擎拒绝自动。

### 6.4 牛仔（150 条）

| 指标 | 结果 |
|---|---:|
| 样本 | 150 |
| `coverage_gap` | 143 |
| `fabric_conflict` | 7 |
| 返回候选 | 7 |
| 自动选中 | 0 |

结论：143 条是真实记录池缺口，不能伪造；7 条有候选但面料冲突，仅展示。未使用其他面料图片替代，未虚构标准色卡。

---

## 7. 测试结果

| 测试 | 结果 |
|---|---|
| `V4.0/tests/test_matching_engine.py` | 12/12 通过 |
| `测试/test_qt_auto_selection.py` | 4/4 通过（旧版 Qt 行为，不代表新引擎） |
| `测试/test_qt_request_id.py` | 通过，两条重复色单 request_id 隔离正常 |
| 全量 Shadow Testing | 10,831/10,831 完成 |

单元测试覆盖：完整 exact 自动、单候选无颜色不自动、相似颜色不自动、厂家冲突、标准色号冲突、`34A`/`34` 不互认、多个 exact 不自动、花型冲突、同码异色、颜色后缀 exact、记录颜色缺失不自动。

注意：Qt 测试仍验证旧版 `app_qt_v2._make_row` 的单候选自动行为；生产 UI 尚未切换到新引擎，因此这 4 个场景通过不代表新引擎已接入桌面端。P0-05 验收前不得把两者混为一谈。

---

## 8. 逐请求差异与证据文件

| 文件 | 用途 |
|---|---|
| `V4.0/data/shadow_v2_decisions_all.jsonl` | 每条请求完整候选、证据、判定、自动勾选、耗时 |
| `V4.0/data/shadow_v2_cases_all.csv` | 10,831 条逐请求新旧对照表 |
| `V4.0/data/shadow_v2_auto_all.csv` | 364 条自动选中明细 |
| `V4.0/data/shadow_v2_old_wrong_still_auto.csv` | 17 条旧判错仍自动，需人工复核 |
| `V4.0/data/shadow_v2_legacy_conflicts.csv` | 36 条旧口径冲突自动 |
| `V4.0/data/shadow_v2_regressions.csv` | 3,559 条旧判对但新引擎不自动，按状态解释 |
| `V4.0/data/shadow_v2_special_*.csv` | 四类专项逐条结果 |
| `V4.0/data/shadow_v2_analysis.json` | 分母、专项召回、旧口径摘要 |

---

## 9. 剩余风险

1. **自动率过低**：3.36% 相对旧版 38.29% 大幅下降；虽然这是取消单候选自动和严格颜色证据的直接结果，但可能显著增加美工复核量。必须用人工真值判断是否可接受。
2. **36 条旧口径冲突**：不能宣称“错误自动选中为零”；其中 17 条旧判错仍自动，17 条为旧未自动。全部需人工查原始色库。
3. **3,559 条旧判对但新不自动**：主要是颜色缺失（1,351 条单候选不足）、相似候选（1,188 条）、标准色号冲突（617 条）等；是否属于“过度拒绝正确卡”必须逐条抽样。
4. **14 条 `ambiguous_exact`**：多个 exact 同时存在，未自动；需要人工确认是否同一色卡重复。
5. **日本棉 210 条 code 缺失**：源数据问题，不应在匹配器里猜。
6. **牛仔 143 条 coverage gap**：真实缺数据，不得用其他面料图片替代。
7. **生产端仍是旧引擎**：`源码/app_qt_v2.py` 未接入 `V4.0/matching`，旧单候选自动勾选仍然存在；P0-05 未签字前不能发布。
8. **无人工 Golden 真值**：dev150/holdout232 仍全部 pending，因此本报告不能给出真实 precision/recall，也不能宣布 P0-03 业务验收通过。
9. **性能口径**：P95 22.13ms 来自离线批量环境，不是桌面端交互；接入前需在真实 Qt 线程模型下复测。

---

## 10. 复现命令

```powershell
cd "C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手"
python "V4.0/tests/test_matching_engine.py"
python "V4.0/audit/run_shadow_v2.py" --scope all
python "V4.0/audit/analyze_shadow_v2.py"
```

约束：不修改公司源表、共享盘原图、`main`；不推送公开仓库；不切换生产引擎；不发布安装包；不接入 AI Agent / 向量库。

# P0-03 受影响文件、模块接口与测试方案

状态：设计阶段，生产匹配引擎保持 V3.8.28，默认 `mode=legacy`。

## 1. 受影响文件

| 文件 | 类型 | 计划改动 | 默认行为变化 |
|---|---|---|---|
| `源码/matching/models.py` | 新增 | `ParsedRequest`、`ResolvedEntities`、`Candidate`、`Evidence`、`MatchDecision` | 无 |
| `源码/matching/parse.py` | 新增 | 复用 `core.Request` 解析结果，补充解析证据与字段缺失标记 | 无 |
| `源码/matching/entities.py` | 新增 | 厂家/面料实体归一层；只读 `V4.0/entities/entities_min.json` 与审核别名 | 无 |
| `源码/matching/index.py` | 新增 | 精确、已审核别名、相似三路索引 | 无 |
| `源码/matching/recall.py` | 新增 | 三路候选召回 | 无 |
| `源码/matching/guards.py` | 新增 | 硬性证据判定矩阵与冲突状态 | 无 |
| `源码/matching/ranking.py` | 新增 | 仅对通过硬守卫的候选排序 | 无 |
| `源码/matching/decision.py` | 新增 | 自动勾选决策；禁止单候选自动勾选 | 无 |
| `源码/matching/diagnostics.py` | 新增 | 状态、原因码、证据链 | 无 |
| `源码/matching/engine.py` | 新增 | 编排 `match()` | 无 |
| `源码/matching/policy.py` | 新增 | `legacy/shadow/v2` 开关与阈值 | 无 |
| `源码/core.py` | 修改 | 增加 `match_requests_v2` 适配入口；原 `match_requests` 保留 | 否 |
| `源码/app_qt_v2.py` | 修改 | 仅增加 mode 传递与 shadow 记录；不改 UI 布局和勾选逻辑 | 否 |
| `源码/review.py` | 修改 | 审查事件增加 `decision_status`、`reason_codes`、`evidence_version` | 否，字段兼容 |
| `源码/audit_index.py` | 修改 | 读取 `decision_status`；旧记录没有字段时按旧口径回退 | 否 |
| `源码/metrics.py` | 修改 | 增加按状态统计；保留旧指标键 | 否 |
| `测试/test_matching_parse.py` | 新增 | 解析层单测 | 无 |
| `测试/test_matching_entities.py` | 新增 | 实体冲突与未知实体 | 无 |
| `测试/test_matching_recall.py` | 新增 | 三路召回隔离 | 无 |
| `测试/test_matching_guards.py` | 新增 | 硬守卫真值表 | 无 |
| `测试/test_matching_decision.py` | 新增 | 自动勾选决策 | 无 |
| `测试/test_matching_properties.py` | 新增 | Hypothesis 属性测试 | 无 |
| `测试/test_qt_matching_behavior.py` | 新增 | pytest-qt 真实界面自动勾选 | 无 |
| `V4.0/audit/engine_shadow.py` | 新增 | shadow 模式逐请求输出 | 无 |
| `V4.0/audit/compare_shadow.py` | 新增 | 旧/新差异报告 | 无 |
| `V4.0/golden/label_tool.py` | 已有 | 开发集人工标注；不写生产规则 | 无 |
| `V4.0/golden/golden_holdout_232.csv` | 已有 | 冻结，只读；不在 P0-03 调试中使用 | 无 |
| 公司测试表/共享盘 | 不修改 | — | — |

## 2. 模块接口

```python
# 源码/matching/models.py
@dataclass(frozen=True)
class ParsedRequest: ...
@dataclass(frozen=True)
class ResolvedEntities: ...
@dataclass(frozen=True)
class Candidate: ...
@dataclass(frozen=True)
class Evidence: ...
@dataclass(frozen=True)
class MatchDecision: ...

# 源码/matching/parse.py
def parse_requests(raw_items: Sequence[dict]) -> list[ParsedRequest]: ...

# 源码/matching/entities.py
def resolve_entities(req: ParsedRequest, catalog: Catalog) -> ResolvedEntities: ...

# 源码/matching/recall.py
def recall(req: ParsedRequest, entities: ResolvedEntities, catalog: Catalog,
          policy: MatchPolicy) -> RecallResult: ...
# RecallResult: exact[], approved_alias[], similar[]

# 源码/matching/guards.py
def evaluate(candidate: Candidate, req: ParsedRequest,
             entities: ResolvedEntities, policy: MatchPolicy) -> GuardResult: ...
# GuardResult: passed, conflicts[], missing[], evidence[]

# 源码/matching/decision.py
def decide(req, entities, recall, guards, policy) -> MatchDecision: ...

# 源码/matching/engine.py
def match(requests, catalog, policy) -> list[MatchDecision]: ...
```

约束：

- `decide()` 只接受通过 `guards()` 的候选参与自动勾选。
- `recall()` 不得写回候选可信度。
- `ranking()` 不得改变 `GuardResult`。
- `MatchDecision.auto_selected=True` 时，`status` 只能是 `exact_match` 或 `approved_alias_match`。
- `mode=legacy` 不调用新引擎；`mode=shadow` 只记录差异；`mode=v2` 必须由 P0-05 显式开启。

## 3. 测试方案

### 3.1 单元测试矩阵

| 模块 | 用例 | 期望 |
|---|---|---|
| parse | 空色号、全角色号、`-`/`#`/`/` | 字段与证据保留，不伪造 |
| parse | 印花、条纹、纯色 | 花型状态明确 |
| entities | 厂家精确/别名/未知 | 未知不得进入精确层 |
| entities | 同码不同厂家 | `manufacturer_conflict` |
| recall | 精确候选存在但相似候选更多 | 精确候选不被相似层覆盖 |
| guards | 色号同、颜色不同 | `same_code_diff_color`，不通过 |
| guards | 面料同、厂家不同 | `manufacturer_conflict`，不通过 |
| guards | 来源为空/占位图 | `source_unreliable`，不通过 |
| decision | 单候选且证据不足 | 展示但不自动 |
| decision | 单候选且精确证据齐全 | 可自动 |
| decision | 综合分高但有硬冲突 | 不自动 |
| diagnostics | 每个状态 | reason_codes 完整 |

### 3.2 属性测试

- Hypothesis 生成色号、颜色、厂家、面料的边界字符串。
- 不变量：
  - 任何硬冲突候选不得 `auto_selected=True`。
  - 同一请求重复执行，非耗时结果一致。
  - 候选数量变化不得改变“证据充分性”判定。
  - 开发集与验收集实体组不得交叉。

### 3.3 Qt 桌面端

- `pytest-qt` 构造真实 `MainWindow`，验证：
  - 精确/审核别名 → 勾选；
  - 相似候选 → 展示不勾选；
  - 同码异色 → 展示冲突、不勾选；
  - 空候选 → 明确缺失、不勾选。
- 保留 `测试/test_qt_auto_selection.py` 四场景和 `测试/test_qt_request_id.py` 的 `do_search` 链路。

### 3.4 回归与验收

```text
pytest 测试/test_matching_*.py -q
pytest 测试/test_qt_matching_behavior.py -q
python V4.0/audit/engine_snapshot.py --mode legacy
python V4.0/audit/engine_snapshot.py --mode shadow
python V4.0/audit/compare_shadow.py
```

验收顺序：

1. legacy 与 V3.8.28 逐请求一致。
2. shadow 差异只记录，不改变 UI。
3. dev150 人工标注完成后，再调整规则。
4. holdout232 只在最终验收运行一次，不逐条调参。
5. 独立验收集错误自动选中为 0，才允许 P0-05 打包流程。

## 4. 明确不在本轮

- 不写新匹配算法。
- 不修改生产 `match_requests` 默认路径。
- 不启用 `mode=v2`。
- 不接入 AI Agent / LLM / Embedding / 向量数据库。
- 不修改公司测试表及共享盘原始数据。

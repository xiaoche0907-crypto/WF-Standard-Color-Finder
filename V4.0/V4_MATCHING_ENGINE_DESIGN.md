# WF Matching Engine 2.0 · 设计文档

状态：**P0-03 设计提案，未切换生产引擎。**
适用版本：V4.0.0 标准色检索准确率专项。
约束：不修改 main、不推送公开仓库、不发布安装包、不接入 LLM / Embedding / 向量库 / Agent 框架。

## 1. 设计目标

查询器要同时满足四个结果，而不是只追求一个“总分”：

1. 能准确查到：精确标准色与已审核别名可以稳定召回。
2. 不能查错：证据冲突时默认拒绝；相似候选、同码异色、跨厂家候选不得自动勾选。
3. 查不到能解释：明确区分“源数据缺卡、字段缺失、召回失败、证据不足、冲突”，不只返回空。
4. 纠正过的问题不再重复：所有判定结论落到 request_id 与证据链，人工纠错可回归。

评分保留，但评分只负责“通过硬守卫后的排序”，不得用于绕过硬守卫，也不得单独作为自动勾选依据。

## 2. 非目标

- 不引入大模型、网络推理、Embedding、向量数据库或 Agent。
- 不重构主程序 UI；本阶段只设计判定内核与适配层。
- 不修改公司测试表、共享盘原始数据或既有审查记录。
- 不把“只有一个候选”当成可靠性证据。

## 3. 分层架构

```text
原始色单
  ↓
L0 请求解析层（parse）
  ↓ ParsedRequest + request_id + 解析证据
L1 实体归一层（entities）
  ↓ 厂家 / 面料 / 色号结构化实体，冲突与未知显式标记
L2 候选召回层（recall）
  ↓ 精确候选 / 已审核别名候选 / 相似候选，三路独立
L3 硬性证据判定层（guards）
  ↓ 每条候选逐项判定：通过 / 冲突 / 证据不足
L4 合格候选排序层（rank）
  ↓ 只在通过硬守卫的候选内排序
L5 自动勾选决策层（decision）
  ↓ 只有精确层或已审核别名层可自动勾选
L6 异常诊断与证据追踪层（diagnostics）
  ↓ 状态、原因、证据、request_id、快照版本
```

### L0 请求解析层

- 输入：原始色单行、厂家文本、面料文本、色号、标准色号、颜色名、花型线索、批次信息。
- 输出：不可变的 `ParsedRequest`，同时保留原始字符串与解析证据。
- `request_id` 继续由 `源码/request_ids.py` 生成，贯穿解析、召回、判定、审查、指标。
- 解析失败或字段为空时，标记 `field_missing`，不得用“猜”补齐后自动勾选。

### L1 实体归一层

- 厂家：以已审核的标准名/别名映射到 `manufacturer_id`；未登记厂家标 `unknown_manufacturer`，只能进入相似候选，不进入精确层。
- 面料：以厂家 + 面料编码/品名映射到 `fabric_id`；同品名跨厂家视为不同实体。
- 色号：保留 `code`、`std_code`、`seq` 的原始含义，不把款号、花号、色号混为一个字段。
- 同一色号在不同厂家、不同面料下不得互相继承“精确”身份。
- 实体归一只使用本地结构化实体表和已审核别名；模糊匹配只用于生成相似候选。

### L2 候选召回层

三路召回必须相互独立：

| 通道 | 用途 | 是否可进入自动勾选 |
|---|---|---|
| 精确召回 | 厂家、面料、色号、颜色名、花型、来源全部按精确规则命中 | 可以 |
| 已审核别名召回 | 颜色名/面料别名经过人工审核并与标准实体绑定 | 可以 |
| 相似召回 | 模糊颜色、模糊别名、同码异色、跨厂家辅助检索 | 不可以 |

召回只回答“有哪些候选”，不回答“哪个一定正确”。候选数量不参与可靠性判断。

### L3 硬性证据判定层

每条候选必须输出逐项证据，不得只给一个综合分：

| 证据项 | 精确层 | 已审核别名层 | 相似候选层 |
|---|---|---|---|
| 厂家实体一致或存在已审核授权关系 | 必须 | 必须 | 可用于检索，不可自动 |
| 面料实体一致 | 必须 | 必须 | 可用于检索，不可自动 |
| 标准色号一致 | 必须 | 必须 | 可用于检索，不可自动 |
| 颜色名称精确一致 | 必须 | 允许审核别名 | 允许相似 |
| 花型不冲突 | 必须 | 必须 | 冲突须提示 |
| 标准色来源可靠 | 必须 | 必须 | 不要求，但必须标注来源 |
| 自动勾选 | 允许 | 允许 | 禁止 |

硬冲突规则：

- 同码异色：同一厂家、同一面料、同一色号但颜色明确不同 → `same_code_diff_color`，只展示诊断，不自动。
- 跨厂家/跨面料：厂家或面料实体不一致且无授权关系 → `manufacturer_conflict` / `fabric_conflict`，不自动。
- 花型冲突：印花/条纹/纯色明确冲突 → `pattern_conflict`，不自动。
- 来源不可靠：标准色卡来源不明、字段为空、只有占位图 → `source_unreliable`，不自动。
- 任一硬字段缺失 → `field_missing`，不得自动。
- 候选只有一条但上述证据不全 → `single_candidate_insufficient`，不得自动。

### L4 合格候选排序层

- 输入只包含通过硬守卫的候选。
- 评分可用于同层内排序，但必须可解释、可复现、无随机性。
- 排序不得改变判定状态；排序第一不等于自动勾选。
- 同分时使用稳定键（记录 ID / 标准色号 / 来源优先级）保证快照可重复。

### L5 自动勾选决策层

自动勾选只有两种合法来源：

1. `exact_match`：全部精确证据通过。
2. `approved_alias_match`：全部硬证据通过，且别名已在审核表中。

以下一律不自动：

- `similar_candidate`：只有一个候选也不自动。
- `single_candidate_insufficient`。
- `same_code_diff_color`。
- `manufacturer_conflict` / `fabric_conflict`。
- `pattern_conflict` / `source_unreliable`。
- `field_missing` / `no_card` / `coverage_gap`。
- 任何综合分高但存在硬冲突的候选。

自动勾选与“展示候选”分离：冲突候选可以展示并标注原因，但默认不勾选。

### L6 诊断与证据追踪层

每个请求输出稳定状态和证据链：

```text
request_id
snapshot_version
parse_status
manufacturer_status
fabric_status
code_status
pattern_status
source_status
recall_paths[]
candidate_evidence[]
decision_status
selected_rid
auto_selected
reason_codes[]
```

建议状态枚举：

`exact_match`、`approved_alias_match`、`similar_candidate`、
`single_candidate_insufficient`、`same_code_diff_color`、
`manufacturer_conflict`、`fabric_conflict`、`pattern_conflict`、
`source_unreliable`、`field_missing`、`no_card`、`coverage_gap`。

指标层按状态分别统计，不能把“错误返回”和“错误自动选中”混为一个分母。

## 4. 数据契约

```python
@dataclass(frozen=True)
class ParsedRequest:
    request_id: str
    business_fingerprint: str
    raw: str
    color_name: str
    manufacturer_text: str
    fabric_text: str
    code: str
    std_code: str
    pattern_type: str
    parse_evidence: tuple[str, ...]

@dataclass(frozen=True)
class ResolvedEntities:
    manufacturer_id: str
    manufacturer_status: str   # exact / approved_alias / unknown / conflict
    fabric_id: str
    fabric_status: str
    code_status: str

@dataclass(frozen=True)
class Candidate:
    rid: str
    record_source: str
    code: str
    color_name: str
    manufacturer_id: str
    fabric_id: str
    pattern_type: str
    source_trust: str

@dataclass(frozen=True)
class Evidence:
    field: str
    expected: str
    actual: str
    status: str                # pass / conflict / missing / not_applicable
    source: str

@dataclass(frozen=True)
class MatchDecision:
    request_id: str
    status: str
    auto_selected: bool
    selected_rid: str
    candidates: tuple[Candidate, ...]
    evidence: tuple[Evidence, ...]
    reason_codes: tuple[str, ...]
```

## 5. 模块与接口

目标目录：

```text
源码/matching/
  __init__.py
  models.py        # ParsedRequest / Candidate / Evidence / MatchDecision
  parse.py         # L0，复用现有解析结果，补充解析证据
  entities.py      # L1，本地实体表 + 已审核别名
  index.py         # 精确/别名/相似三路索引
  recall.py        # L2，三路召回
  guards.py        # L3，硬证据判定与冲突矩阵
  ranking.py       # L4，仅对合格候选排序
  decision.py      # L5，自动勾选决策
  diagnostics.py   # L6，状态与证据链
  engine.py        # 编排入口
  policy.py        # 开关、阈值、版本号
```

对外接口：

```python
def match(
    requests: Sequence[ParsedRequest],
    catalog: Catalog,
    policy: MatchPolicy,
) -> list[MatchDecision]:
    ...
```

适配策略：

- `mode="legacy"`：保持 V3.8.28 现有 `core.match_requests`，用于回归与回滚。
- `mode="shadow"`：同时运行旧引擎和新引擎，只记录差异，不改变 UI、不改变自动勾选。
- `mode="v2"`：新引擎接管候选与判定；只能在 P0-05 验收签字并完成独立验收集后开启。

## 6. 受影响文件与改动边界

| 文件/模块 | 改动 | 是否改变现有行为 |
|---|---|---|
| `源码/core.py` | 增加 `match_requests_v2` 适配入口；`Request` 不改现有解析规则 | 否，默认 legacy |
| `源码/matching/*` | 新增 L0–L6 模块 | 否，未接入默认路径 |
| `源码/app_qt_v2.py` | 仅增加 mode 读取与 shadow 证据展示预留；不改 UI 布局 | 否 |
| `源码/request_ids.py` | 复用，不改变 ID 规则 | 否 |
| `源码/review.py` | 审查事件增加判定状态与证据字段；保留原字段兼容 | 否 |
| `源码/audit_index.py` | 按 request_id 读取新状态；保留旧索引兼容 | 否 |
| `源码/metrics.py` | 增加按 decision_status 的统计口径 | 否，旧口径保留 |
| `测试/test_matching_*.py` | 新增单元、属性、回归测试 | 否 |
| `V4.0/audit/engine_snapshot.py` | 增加 `mode=legacy/shadow/v2` 输出 | 否 |
| `V4.0/audit/compare_engine_versions.py` | 支持逐请求状态/证据/自动勾选对比 | 否 |
| `V4.0/golden/*` | 标注工具读取 dev150；holdout 只读 | 否 |
| 公司测试表/共享盘 | 不修改 | — |

## 7. P0-03 测试方案

### 7.1 单元测试

- `parse`：厂家、面料、色号、标准色号、花型、空字段、特殊字符、全角/半角、重复色单。
- `entities`：精确厂家、已审核别名、未知厂家、跨厂家同码、同厂家跨面料。
- `recall`：精确候选、别名候选、相似候选三路互不污染；空候选不报错。
- `guards`：逐项真值表；任一硬冲突不得通过；字段缺失不得通过。
- `decision`：单候选但证据不足不自动；精确单候选可自动；相似多候选不自动；同码异色不自动。
- `diagnostics`：状态码与 reason_codes 完整；request_id 不丢失。

### 7.2 属性测试

使用 Hypothesis 生成：

- 色号：数字、字母、`-`、`#`、`/`、空格、全角字符。
- 颜色：空、同义别名、相似颜色、同码异色。
- 厂家/面料：空、重复、跨厂家、特殊符号。
- 性质：任意输入不得产生“硬冲突 + 自动勾选”；重复执行结果稳定；候选顺序不改变决策状态。

### 7.3 桌面端行为测试

使用 pytest-qt：

- 真实 `MainWindow` 行构建，验证“自动勾选”只发生在 `exact_match` / `approved_alias_match`。
- 单候选证据不足：展示候选但不勾选。
- 同码异色/跨厂家：展示并标记冲突，不勾选。
- 空候选：明确缺卡，不产生自动选中。
- 同时保留离屏 4 场景与 `do_search` request_id 端到端测试。

### 7.4 快照与回归

- 旧引擎 `legacy` 对 V3.8.28 固定快照必须逐请求完全一致。
- 新引擎 `shadow` 只输出差异，不改变旧结果。
- `v2` 在开发集 150 条上运行；holdout 232 条保持冻结，只在阶段验收时运行一次。
- 任何规则修改都必须重跑开发集；holdout 不得逐条调参。
- 报告同时输出 Precision、Coverage、覆盖内 Recall、整体正确率、Top-K、错误自动选中率、真实缺卡率和 P50/P95。

### 7.5 验收门槛

- 独立验收集错误自动选中 = 0。
- 相似候选自动勾选 = 0。
- 硬冲突被综合分覆盖 = 0。
- request_id 全链路可追踪 = 100%。
- 查询结果证据可追溯 = 100%。
- 开发集和验收集实体组重叠 = 0。
- P95 不明显退化（同环境同快照对比）。

未满足任一条，不切换生产引擎，不宣称准确率提升。

## 8. 实施顺序

1. 冻结设计文档与接口，不写生产判定。
2. 实现 L0–L2 与 L3 守卫矩阵，默认 legacy；只跑单测。
3. 用 dev150 建立 shadow 差异报告；人工标注完成后才允许调整规则。
4. 在 dev150 上迭代精确层、别名层、冲突状态。
5. 冻结规则后，holdout 只跑一次；由监工签字。
6. P0-05 通过后才允许 `mode=v2` 与发布流程。

## 9. 风险与待确认

- 厂家/面料实体表仍不完整，未知实体只能进入相似候选；需继续做只读数据治理。
- 颜色别名必须人工审核；未审核别名不能进入自动勾选。
- 日本棉 `code` 缺失、牛仔测试表无图片列属于源数据问题，不能靠匹配引擎虚构标准卡。
- 评分阈值仍需开发集确定，但阈值不能替代硬守卫。
- 本文件是设计提案，不代表 P0-03 已实施，也不代表 V4.0.0 当前准确率已提升。

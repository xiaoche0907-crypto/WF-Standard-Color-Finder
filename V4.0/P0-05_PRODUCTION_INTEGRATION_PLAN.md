# P0-05 最小化生产接入方案

状态：**方案待监工批准，未改代码、未切换默认引擎。**  
目标：用现有 Qt 界面验证新引擎，不重构 UI、不改业务源表、不改默认 legacy 行为。

## 1. 接入边界

只替换“请求 → 候选 → 自动勾选”这一段决策：

```
legacy:  core.match_requests(reqs, records)
v2:      matching.evaluate_requests(reqs, records, config=EngineConfig(...))
```

不改变的：

- 现有 Qt 主界面、三栏布局、表格、详情面板；
- 现有候选卡片和原图下载路径；
- 现有复制/批量复制逻辑；
- 现有生产数据读取方式；
- 现有审查库写入与 request_id 追踪。

## 2. 适配层

新增 `V4.0/matching/ui_adapter.py`（仅方案，不先改主程序）：

输入 `RequestDecision`，输出 UI 当前需要的 `cand` 结构：

- `rid`、`code`、`std_code`、`color`、`fabric_name`、`manufacturer`、`image_url`；
- `score` 仅用于排序展示；
- `auto_selected` 只取 `exact_match` / `approved_alias_match`，默认不包含补偿；
- `evidence` 与 `reject_reasons` 只进入详情，不改变主界面布局；
- 无候选、候选为空、来源不可靠均不自动。

约束：适配层不写入记录、不下载图片、不碰 Qt 控件状态；自动勾选由 UI 读取 `auto_selected` 后统一设置。

## 3. Feature Flag

建议新增环境变量/配置：

```
WF_MATCH_ENGINE=legacy|shadow|v2
```

- `legacy`：默认，保持现状；
- `shadow`：legacy 结果给用户，v2 只记录差异，不改勾选；
- `v2`：新引擎结果进入 UI，自动勾选仍受 `allow_color_missing_identity_auto=False` 约束。

任何情况下不得把 `v2` 设为默认，直到监工书面验收。

## 4. 真实 Qt 端到端用例

在现有界面执行，不新建 UI：

1. 单条唯一 exact：确认自动勾选，候选卡与旧版一致；
2. 单候选但颜色缺失：确认不自动，只显示待确认；
3. 相似颜色：确认不自动；
4. 厂家/面料/色号/花型冲突：确认硬拒绝；
5. 多 exact：确认不自动且提示歧义；
6. 原图下载与批量复制：确认路径、文件名、失败重试不变；
7. 审查索引 request_id：确认每条请求可回查；
8. 回滚：把 `WF_MATCH_ENGINE` 切回 `legacy`，确认无需清理状态即可恢复旧行为。

验收截图、失败日志、request_id 清单单独保存，不修改公司源表。

## 5. 回滚设计

- 新引擎无状态，不写生产表；
- 只通过 feature flag 切换；
- 回滚不依赖数据库迁移；
- 保留 legacy `core.match_requests` 原路径；
- 若 v2 出现异常，默认直接回 legacy，不在线修复规则。

## 6. 进入真实接入的前置条件

- P0-04 报告监工初审通过；
- 1,706 条唯一身份提案完成抽样人工确认；
- 17 / 36 条高风险样本完成独立复核；
- Golden dev150 至少完成首批标注；holdout232 保持隔离；
- Qt E2E 用例全部通过；
- 安全治理完成或明确只做本地离线验收。

未满足以上条件，不切换 `WF_MATCH_ENGINE`，不制作正式安装包。

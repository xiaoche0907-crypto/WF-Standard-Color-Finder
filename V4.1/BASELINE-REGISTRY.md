# V4 基线登记表（BASELINE REGISTRY）

用途：把「同一个 10,831 条请求快照、不同口径下自动勾选数不同」的原因固定下来，避免以后混用基线。
本文件是口径记录，不是效果报告。所有新结论必须标注使用的配置号（C1–C4）。

## 一、四个配置与自动勾选数

| 配置 | 请求对象来源 | 候选池 | 自动勾选 / 精确匹配 |
| --- | --- | --- | --- |
| **C1**（V4.0 shadow，2026-12-18 冻结） | `order_requests.json`（order_version 667111）经 `run_baseline.make_req` | 快照测试表 1,423 条（test_version 70832），按品类分池 | **364** |
| **C2** | 同上（快照请求） | 当前 dd 索引中测试表 1,496 条 | **376** |
| **C3**（Preview 3 回归 A 组） | `baseline_cases_all.csv` 重建 `core.Request(color, fabric, '', raw)` + brand/code/std_code | dd 索引 11,812 条（仅喂测试表 1,496 条时同为 394） | **394** |
| **C4**（Preview 3 回归 B 组） | 同 C3 | 同 C3，经插件字段补全 | **398** |

364 → 376 → 394 的差额不是引擎变化（用当前代码重跑 C1 仍稳定得到 364，见 `audit/shadow_recheck_metrics_all.json`），而是**请求重建方式**与**记录版本**两件事。

## 二、差额归因（同 10,831 条请求，单变量实验）

| 单变量 | 做法 | 结果 |
| --- | --- | --- |
| 候选池 | 快照请求固定，池从 1,423 换成 dd 测试表 1,496 | 364 → **376**（+12，记录版本差异：新增/修订的标准色记录） |
| 请求对象 | 池固定为 dd 测试表，请求从快照 `make_req` 换成 CSV 重建 | 376 → **394**（+18） |

请求对象这一步共造成 **436 条状态变化**（不是只有 18 条）：其中 `code_conflict → single_candidate_insufficient` 129 条、`code_conflict → similar_candidate` 110 条为主。方向是单向的——18 条在 CSV 口径下变精确，快照口径下变精确的是 **0 条**。

机制（`make_req` vs CSV 重建）：

- 快照侧 `make_req(x)` 只传 `color / fabric / raw`，且 `inner=raw`、`code` 默认为空，靠引擎从文本再解析；
- CSV 侧直接带 `brand`、`std_code`（如 `盛氏布行-SD2548-10支精棉高品质卫衣-120-A(WF023)` 带 `std_code=120-A`），厂家与标准色号是确定值而不是猜出来的。

所以 C3 高于 C1 的部分，主要来自「请求里本来就有结构化字段」，而不是匹配算法变强。这也解释了为什么插件补字段只在 C3→C4 上多出 4 条：能被文本解析出来的，C3 早就解析出来了。

## 三、使用规则

1. **364 只能与 C1 同口径的结论比较**，不得与 394/398 混用；引用时必须写「C1 口径」。
2. V4.1 起，正式比较基线为 **C3 = 394**；插件增强的增益只能写成 **C3→C4（+4）**。
3. 今后任何回归需同时记录：配置号、dd 索引条数、快照 `baseline_cases_all.csv` 的 sha256、引擎 `APP_VERSION`。

本轮固定值（可直接抄进报告）：

| 项 | 值 |
| --- | --- |
| 快照 `V4.0\data\baseline_cases_all.csv` | 10,831 条 · SHA256 `1F8ABF4D5D165C054AB15D1D2117CE936C0666CC324F44143EC0916AF969676F` |
| dd 索引 | 11,812 条（测试表 1,496 条） |
| 插件索引 | `4190e0a4` · 11,932 条 · 2026-12-19 05:51 |
| 交付 EXE | `V4.1\dist\WF标准色查询助手_V4.1Preview3\WF标准色查询助手_V4.1Preview3.exe` · SHA256 `E4EFF83109AFA7E99FD25085654EC18ED471FCBEB54666AE29EC1CD53C277915` |
4. 候选池必须写清是「快照测试表」还是「dd 全量索引」——同一批请求下两者差 12 条自动勾选。

## 四、复现命令

```powershell
cd E:\标准色查找器\new-chat\标准色助手
python V4.0\audit\run_shadow_v2.py --scope all --out-prefix shadow_recheck   # C1，复现 364
python V4.1\audit\probe_baseline_pool.py                                     # C1 池 vs dd 池（P_all 自校验 394）
python V4.1\audit\probe_baseline_req.py                                      # 请求来源对照（376/376）
python V4.1\audit\probe_baseline_case_diff.py                                # 436 条差异逐条落盘
python V4.1\audit\preview3_regress_10831.py                                  # C3/C4，394/398
```

证据文件：`V4.0\data\shadow_recheck_metrics_all.json`、`V4.1\audit\baseline_364_vs_394.json`、`V4.1\audit\baseline_req_vs_pool.json`、`V4.1\audit\baseline_case_diff.json`、`V4.1\audit\preview3_regression_10831.json`。

## 五、状态语义补充（重要）

「已连接」只表示**索引可读**，不代表**数据已实时同步**：

| 显示 | 真实含义 | 是否最新 |
| --- | --- | --- |
| 已连接 · 安装包内置索引 | 用的是随程序发布的冻结快照（当前 4190e0a4，2026-12-19 05:51 生成） | 否，快照即最新版本 |
| 已连接 · 自定义索引（`WF_PLUGIN_INDEX`） | 读取指定文件，可能是任意时间导出 | 取决于该文件 |
| 离线缓存 | 数据源不可用，回落到最后一次有效索引 | 否 |
| 缓存过期 | 缓存超过有效期（默认 168h） | 否，且已过期 |

插件侧本轮**没有**实现增量同步（按裁决暂缓），因此不存在「钉钉在线/离线」的实时状态。要判断钉钉是否在线，只能看插件自身的边栏状态，查色器不代办。

## 六、待办（下次构建执行，不改当前已验收 EXE）

1. 状态卡文案把「已连接」改为「索引可用 · 内置快照」一类，消除「实时同步」歧义。
2. 缓存命中时在顶栏加一枚常驻小角标，避免用户只在设置里才看到状态。
3. 回归脚本的 `new_auto_safe` 自动判据重写（现按 `fabric` 子串比较，遇「厂家-色号-面料」写法会失效，本轮安全结论来自人工逐条核对）。
## 七、Preview 4 构建登记（2026-12-19）

| 项 | 值 |
| --- | --- |
| 版本号 | `V4.1.0-preview4`（`APP_VERSION`） |
| EXE | `V4.1\dist\WF标准色查询助手_V4.1Preview4\WF标准色查询助手_V4.1Preview4.exe` |
| 大小 | 6,055,952 B |
| SHA256 | `4513DB002A8CDE655D3A4C826C963CCDE6C0E8B50E61AF27FC194437114D1C0F` |
| 匹配引擎 | 未改动（仍是 C3=394 / C4=398 那套判据，阈值零调整） |
| 本轮改动 | 模式分离、三态业务语义、技术信息收进开发者模式、详情与候选净化、下载计数、产品图拦截 |
| 追加（UIUX 重构） | 三栏标题 y=70 对齐、控件高度令牌化、用户模式再精简、设置浮层可滚动、详情空态、候选行 32px、抽屉避让底部操作条、6px 细滚动条 |
| 回归 | `V4.1\audit\preview4_gui_report.json`、`preview4_responsive.py`、`preview4_uiux.py`（issues: []）、`preview4_dpi.py`（代理）、EXE 实机 `p4u_exe_*.png`；口径见 `PREVIEW4-UIUX-ACCEPTANCE.md` |
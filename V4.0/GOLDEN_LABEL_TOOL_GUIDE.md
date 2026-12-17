# Golden Dataset 标注辅助工具说明

启动：

```text
cd C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手
python V4.0\golden\label_tool.py
```

## 功能

- 逐条查看开发集 150 条原始色单。
- 显示厂家、面料、色号、颜色、花型、快照版本。
- 按中性顺序展示候选标准卡；默认隐藏算法排名、分数、推荐和自动勾选结论。
- 展示候选缩略图（读取本机 `dd_images` 缓存）；同时显示来源字段。
- 三种人工真值：
  - `有正确卡`：必须勾选真实记录 ID。
  - `无正确卡`：允许不勾选候选。
  - `证据不足 / 无法确认`：保留 pending，不强行判真值。
- 记录审核人、审核理由、审核时间。
- 自动保存进度到 `V4.0/golden/golden_dev_150_annotations.json`，并导出 `golden_dev_150_annotations.csv`。
- 快捷键：`1` 有正确卡，`2` 无正确卡，`3` 无法确认，`N` 下一条，`P` 上一条；顶部按钮可保存导出。

## 边界

- 工具不写生产规则，不自动生成真实标注。
- 工具不读取 `auto`、分数、排名作为默认答案；候选只作为证据供人工判断。
- 工具只读取开发集；独立验收集 `golden_holdout_232.csv` 不在此工具加载。
- 标注结果写入独立文件，不覆盖 `golden_v1.csv`。
- 图片缓存来源为本机钉钉缩略图缓存；没有缓存时显示“无缩略图”，不伪造图片。

## 输出字段

标注 CSV 保留原 Golden 字段，并增加 `labeled_at`。核心真值字段：

```text
expected_status        # correct / no_card / pending
expected_record_ids    # 逗号分隔的真实记录 ID；无卡时为空
review_status          # 与 expected_status 一致
reviewer
review_reason
labeled_at
```

在人工审核完成前，所有记录保持 `pending`，不得用于证明准确率提升。

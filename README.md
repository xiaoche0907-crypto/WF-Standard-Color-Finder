# WF-Standard-Color-Finder

WF 沃芙 **标准色查询助手**（ColorSync 对色工作台）的源码仓库。

当前版本：**V3.8.10**（2026-12-15）

- GitHub 仓库：<https://github.com/xiaoche0907-crypto/WF-Standard-Color-Finder>
- V3.8.10 发布与安装包下载：<https://github.com/xiaoche0907-crypto/WF-Standard-Color-Finder/releases/tag/v3.8.10>

## 功能

- 粘贴色单，按「品类 + 厂家 + 面料款号/品名 + 标准色号 + 颜色」匹配钉钉测试表中的标准色卡。
- 支持多行色单、左右/大身/里布等部位拆分，按色单行首名称导出图片。
- V3.8.8 增加四道硬守卫：色号结构精确、厂家对得上、面料款号/品名有证据、颜色对得上。
- V3.8.10 新增「面料品名」独立字段：品名不再被 (WFxxx)/款号顶掉，确认表分列显示品名、款号、色号；盛氏 SD301-1、瑞利 A73 均显示「彩棉拉架」。
- V3.8.10 继续保留「缺失标准色审查」：查不到的标准色自动落盘，按颜色聚合，六层诊断字段/召回/守卫/测试表缺卡，可导出 CSV。
- 无精确标准卡时显式显示「无标准色」，不再用近似颜色、同色号其他面料或条纹顶纯色。
- 支持共享盘一键更新：下载、SHA256 校验、静默安装、自动重启。

## 仓库结构

```text
源码/                 # 主程序、匹配核心、钉钉读取、更新模块
测试/                 # 回测与错误分析脚本
安装包/               # Inno Setup 脚本、静默升级脚本（安装包本身走 Release）
docs/                 # 全品类核查报告与交付说明
README.md             # 本文件
requirements.txt      # Python 运行/打包依赖
```

## 环境

- Windows 10/11 x64
- Python 3.11+（本机验证：3.13）
- PySide6 6.12.1
- PyInstaller 6.22.3
- Inno Setup 6（打包安装包时）

```bash
python -m pip install -r requirements.txt
```

## 开发运行

```bash
python 源码/app_qt_v2.py
```

首次运行需要在程序内登录钉钉测试表；登录态保存在本机 `%LOCALAPPDATA%\标准色查询助手`。

## 打包

1. 修改 `源码/app_qt_v2.py` 中的 `APP_VERSION`。
2. 复制并修改对应版本的 `.spec` 与 `.iss`。
3. 构建：

```powershell
python -m PyInstaller --noconfirm --clean `
  --distpath .\源码\dist --workpath .\源码\build `
  .\源码\WF沃芙_标准色查询助手_v3.8.10_onedir.spec
```

4. 用 Inno Setup 编译 `安装包/WF沃芙_标准色查询助手_v3.8.10.iss`。
5. 将安装包作为 GitHub Release 资产上传；共享盘 `update.json` 指向同一版本。

## 准确度基线（V3.8.8）

- 测试表：1,408 条标准色（1,410 行图片）
- 下单表：10,831 条颜色请求
- 严格标准色覆盖：3,427 / 10,831（31.64%）
- 算法返回：2,579 条；正确 2,548 条；错误 31 条
- 返回图精确率：**98.80%**
- 覆盖内召回：74.4%
- 无精确标准卡：7,404 条；另有 848 条因款号/颜色不精确被硬守卫拒绝

报告见 `docs/全品类标准色覆盖核查_20261215.html`。

## 一键更新

默认更新源：`\\172.21.11.221\后期部\标准色\_软件更新`

发布时放置：

- `WF沃芙_标准色查询助手_安装包_v3.8.10.exe`
- `update.json`（version / installer / size / sha256 / published_at）

客户端启动后自动检查；顶栏出现「更新到 V3.8.10」，点一次完成下载、校验、静默安装和重启。

## 说明

- 仓库不提交安装包、构建产物、钉钉登录态和运行数据；安装包通过 GitHub Releases 发布。
- 标准色图片版权归原面料厂家/测试表所有，仓库只保存程序与核查结果。

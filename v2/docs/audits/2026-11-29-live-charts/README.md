# 动态图隔离演示

该库复用了黄金和市场核心资料，所有数据库记录均为合成。黄金图是 COMEX 序列，现货正文分别保留。数据经 Serendipity 既有入库函数写入同结构隔离数据库，由 loopback 只读查询服务提供 ECharts 曲线。正式服务尚未集成。需要本机服务运行才能显示实时图，服务停止后正文、静态图和历史版本仍可读。

## 启动

从项目根执行以下命令，保留此终端；完成后 Ctrl+C 停止。无需安装插件或开启系统调度。

```powershell
python -m scripts.obsidian_market.live_chart --database v2/docs/audits/2026-11-29-live-charts/serendipity-isolated.db --archive v2/docs/audits/2026-11-29-live-charts/vault/分区/Serendipity/来源/动态图版本 --library v2/frontend/node_modules/echarts/dist/echarts.min.js
```

## Obsidian 桌面复现步骤

桌面启动问题已修复，实际显示、自动刷新与历史回查通过。见 [桌面验收回执](desktop-receipt.md)。下列阶段命令供后续复现，成功项无需重复运行。

1. 在 Obsidian 管理库窗口选择“打开本地仓库”，打开本目录 vault 文件夹。避免选择正式库。
2. 打开 首页.md，分别进入黄金与市场核心资料，切换阅读模式。确认动态框中有中文标题、曲线、单位、截止日、版本和更新时间，宽度正常且无裁切。黄金图注明 COMEX，不能当成现货。
3. 在另一个项目终端执行下述 stage 命令。每个阶段等约 2–4 秒，不重开笔记，检查曲线及版本自动变化。gold 与 market 两页分别查看并留截图。

```powershell
python v2/docs/audits/2026-11-29-live-charts/exercise.py baseline
python v2/docs/audits/2026-11-29-live-charts/exercise.py updated
python v2/docs/audits/2026-11-29-live-charts/exercise.py missing
python v2/docs/audits/2026-11-29-live-charts/exercise.py corrected
python v2/docs/audits/2026-11-29-live-charts/exercise.py empty
python v2/docs/audits/2026-11-29-live-charts/exercise.py restored
```

4. baseline 应见 3 点，黄金 3000/3100/3200，市场 42/50/64。updated 增第四点 3300/70。missing 的 11-26 应为空且断线。corrected 的 11-26 应变为 3050/47。empty 显示无数据且无曲线。restored 恢复 4 点。
5. 停止服务，已打开的框应在下一次刷新报数据源不可用并清空曲线。再启动服务，框应自行恢复。直接在服务关闭时首次打开笔记，iframe 可能显示浏览器连接错误，属于依赖停机；此时使用静态图和历史来源。
6. 点击正文“当时的完整数据版本”，应在库内打开历史 Markdown 表，末值仍为黄金 3200、市场 64，并可查原 JSON、来源版本和指纹。更正后的动态值不能覆盖这个版本。
7. 核手写、旧的截止日判断、原静态图与 CSV 保留，写 desktop-receipt.md 记录 Obsidian 版本、各截图和逐项结果。本包已由 Agent 完成桌面验收，无需用户补验。

程序运行证据、14 张无头浏览器截图和 program-verification.json 均属图表运行核验，不能代替本节桌面检查。

## 真实 Serendipity V2 数据源后续

本包所有更新/缺失/更正数据仍为合成隔离数据。真实库只读适配、指标覆盖、时效及S4边界另见[2026-11-30 数据库图表接入回执](../2026-11-30-serendipity-db-charts/acceptance.md)。

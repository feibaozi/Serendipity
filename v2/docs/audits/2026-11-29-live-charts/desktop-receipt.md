# Obsidian 桌面补验回执

2026-11-29，S4 合成隔离。Obsidian 1.13.7，窗口 16386074，本地仓库为本目录 vault，阅读模式。由施工主 Agent 实际操作并自行验收。此前 14 项图表运行检查未重跑。

## 启动问题已修复

Node MCP 服务进程仍在运行，内核写入所引用的临时目录缺失。只读检查启动日志、进程 TEMP 和保留路径后，恢复 16 个缺失空候选目录，sky.list_windows 随即成功。恢复过程中未替换运行时文件或重启其他会话。后续仅保留已生成 kernel 资产的活动目录，15 个仍为空的新增候选目录已清理；原先存在的目录保留。目录消失的具体原因未知。[修复记录](desktop-runtime-repair.json)。

## 桌面判据全部通过

| 判据 | 实际观察与证据 |
|---|---|
| 黄金显示 | 首页进入黄金核心资料，标题、美元/金衡盎司、截止日、版本和曲线可见。[原图](desktop/gold-before.png) |
| 黄金原位刷新 | 同一笔记保持打开，无刷新或重开操作，经既有入库函数新增 11-29 合成报价，曲线由末值 3300 自动增加至 3400，版本变为 689d826a15bc。[更新后](desktop/gold-auto-updated.png) |
| 黄金历史回查 | 点击正文“当时的完整数据版本”，实际打开指纹命名的库内历史表，11-27 末值仍为 3200，来源 synthetic/live-chart、版本 baseline。[历史表](desktop/gold-history.png) |
| 市场显示 | 从首页进入市场核心资料，% 单位、截止日和曲线可读。[原图](desktop/market-before.png) |
| 市场原位刷新 | 同页保持打开，再新增 11-30 合成观测，末值由 75 自动增加至 76，版本 fc6be4c22aec。[更新后](desktop/market-auto-updated.png) |
| 市场历史回查 | 点击正文版本链接，实际打开历史表，11-27 末值仍为 64，来源和 baseline 版本可读。[历史表](desktop/market-history.png) |
| 排版修正 | 六点时原 410 高度出现内部滚动条，两页 iframe 高度调整为 480；重新观察两页，标题、曲线及全部数值可读。[黄金最终](desktop/gold-layout-final.png) · [市场最终](desktop/market-layout-final.png) |

每张桌面截图旁的同名 JSON 保存窗口标识、真实可访问树、截图标识与时间。上述数据为合成，11-30 为模拟时间。新增资料经 desktop_increment.py 调用项目现有入库函数，仅写本包数据库。[两次入库](desktop-ingest-2026-11-29.json) · [第二次](desktop-ingest-2026-11-30.json)。

[文件核验](desktop-verification.json)确认 122 个既有文件不变，仅两页 iframe 高度有意变化，字节替换复核除此之外全部保持，因此手写、历史判断和旧出处均保留。[布局差异](desktop-layout-diff.json)。本轮未另做语义维护判断，未复跑缺失和更正用例，其证据继续使用此前通过的程序回执。

本轮隔离窗口已关闭，本地服务经 Ctrl+C 停止。之前已有的其他 Obsidian 窗口保留。示例需按 README 启动服务后打开。当前无桌面验收阻点，停在 S4。正式数据、正式服务集成和常驻启用仍需另行批准。

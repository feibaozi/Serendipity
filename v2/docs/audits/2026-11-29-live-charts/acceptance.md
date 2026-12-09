# 动态图隔离验收回执

状态为合成隔离验收通过，停在 S4。数据与图表运行沿用此前 14 项证据，Obsidian 桌面显示、原位自动刷新和历史回查已补验通过，见 [桌面回执](desktop-receipt.md)。

## 实现与证据

复用 Serendipity 现有 overseas commodity 与 market breadth 表结构和入库函数，在本目录独立 SQLite 数据库写合成资料。新建 loopback 只读服务，ECharts 使用项目既有依赖，Obsidian 以 iframe 绑定。未接正式数据库、正式服务或调度。黄金绑定 COMEX 合成序列，正文现货口径保留并明确区分。

[示例首页](vault/首页.md) · [启动和桌面补验步骤](README.md) · [图表服务](../../../../scripts/obsidian_market/live_chart.py) · [夹具脚本](exercise.py)。

[program-verification.json](program-verification.json)记录无头 Edge 中实际加载 ECharts 的 14 个运行用例。两序列各覆盖 baseline、更新、NULL 缺失、更正、全空、恢复及连接中断后恢复。核 chart.getOption 的实际数值、缺失断点设置和状态文字，留每阶段 PNG。不是固定回件或仅查接口。黄金更正 3100→3050，市场更正 50→47；增加的第四点分别为 3300 和 70。缺失处断线、不补零，空集清图，连接异常清除实时曲线并显示不可用。

历史判断绑定内容指纹命名的 Markdown 数据表和原始 JSON，每次新数据保存新版本。程序核对 104 个既有文件保持，涵盖正文、手写、历史、原图表及旧数据版本。正文基准末值 3200/64 在数据更正后仍可查。所有本轮使用版本均复核内容指纹，[reader-check.json](reader-check.json)登记库内链接检查。图表刷新没有触发 Agent 正文改写。

## 原阻点与适用范围（桌面阻点已修复）

[desktop-blocker.json](desktop-blocker.json)记录 Node 桌面和 CUA 工具都报 failed to write kernel assets，重置重试仍失败。没有取得 Obsidian 窗口或截图，不能认定 iframe 在 Obsidian 中已显示。14 张 PNG 是无头 Edge 图表证据。README 给出启动、阅读模式、分阶段切换、历史版本回查和停机恢复的逐步补验流程。

施工时初次夹具因 Python 导入顺序命中了根 app.py，出现 Streamlit 上下文警告并失败。已改为后端包优先，再成功运行隔离夹具。缺失商品收盘价被现有入库规则拒绝，因此 NULL 用例明确由夹具直接修改合成数据库，正常更新和更正仍经过既有入库函数。

桌面工具恢复后已从实显判据继续并完成，已通过的 14 项未重跑。当前唯一下一步为等待用户指定下一隔离任务或单独批准正式启用。正式数据质量、正式服务部署和长期常驻均未验。服务验收后停止，需按 README 启动才能演示动态图。未经单独批准不进入 S5。

## 桌面续验完成

此前未取得窗口的记录保留为历史。最新结果以 [desktop-receipt.md](desktop-receipt.md) 为准，含 8 张实际 Obsidian 截图及真实可访问树，122 个既有文件保持，两页仅增加 iframe 高度。动态图已在实际笔记内自动更新，历史表链接已逐页点击回查。

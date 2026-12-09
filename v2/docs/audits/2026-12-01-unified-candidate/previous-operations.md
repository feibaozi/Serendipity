# 启停与接入说明

当前S4。正式新闻投递、系统调度关闭；Codex手动维护；首批四份核心资料均待用户审核。private按禁读规则执行。

## 只读准备

项目根运行：

```powershell
python -m scripts.obsidian_market.preparation 'D:/个人知识库'
```

只核明确公共配置和四页审核属性，不扫描主库，不读取private，不创建状态或入口件。`prepare_news(snapshot, result)` 接收既有新闻匹配流程冻结快照，输出非合成材料及工作流状态；有正文才记为待Agent筛选，摘要为待补正文。它不读取数据库、不抓取、不写入、不入队。当前正常新闻hook仍保持合成隔离限制，真实根不得绕过。配置JSON是说明，服务不消费它。

## 新闻关闭

不设置 `SERENDIPITY_PERSONAL_VAULT_ROOT`。不将真实库配成合成环境。关闭脚本仅清当前进程环境及其后代：

```powershell
. './v2/docs/releases/2026-11-29-personal-knowledge-candidate/config/disable-delivery.ps1'
```

既有应用需按原入口重启才能继承环境变化；本轮未重启或修改正式进程。当前无正式启用命令；生产写入开关及正式队列执行留待独立S5授权。

## 图表手动启动与停止

在项目根手动运行，保持终端，结束按Ctrl+C：

```powershell
python -m scripts.obsidian_market.live_chart --source-mode serendipity-v2 --database data/serendipity_v2.db --archive 'D:/个人知识库/分区/Serendipity/来源/动态图版本' --library v2/frontend/node_modules/echarts/dist/echarts.min.js
```

仅监听127.0.0.1:8874；SQLite只读。不启动新闻采集或投递。只允许指定归档目录新增不可变版本、更新两索引；窗口切换不新增。首次使用新算法按指标新增完整基线。停服后图框不可用，正文及固定历史仍可读。当前数据较旧，来源/截止日以图框为准。

## 审核与停止边界

四核心页任何内容更新先提差异，由用户审批，基准变化重新提审；开发审批只在隔离副本。停止或失败保留原件、待审和回执，不清空入口。发生路径/来源/手写冲突停止该项，继续独立项。原件清理由用户审核，不自动删除。


接入准备：目录/字段/版本和关闭边界通过。六源时间契约已核实，隔离副本标准化完成；真实103条仍有日级日期/缺正文/字段不完整，未声称可正式投递。见[最新时间验收](../../audits/2026-12-01-news-time/acceptance.md)。正式数据库、投递和调度均未改变。


日级准入更新：隔离区允许YYYY-MM-DD并保留精度/区间，不补造瞬时。正常入口以冻结元数据重放并实际补齐官方PDF2件；实时Relay格式错误仍待排查。独立Agent完成55候选→10投递→8不改/2待审，0采纳。正式根写入未启用。见[最新回执](../../audits/2026-12-01-day-news/acceptance.md)。


实时Relay状态（2026-12-01）：anns_d/news/cctv_news均返回HTTP200/string404。本地错误识别已修复为endpoint_not_found，正常入口实测仍失败。需供应商服务恢复或当前接口文档，未改URL/凭据、未重跑旧维护闭环，正式投递关闭。见[最新排查](../../audits/2026-12-01-relay-live/acceptance.md)。


AKShare央视实时独立验证（2026-12-01，S4）：正常window入口禁用历史读取，实际联网15条→隔离库→Agent自主2投13不投→维护1不改/1待审，0采纳，四页不变。Relay单项阻点保留，不阻塞此来源。正式投递仍关闭。见[最新验收](../../audits/2026-12-01-akshare-live/acceptance.md)。

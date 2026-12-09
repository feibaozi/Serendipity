# Serendipity 正式接入候选包

2026-12-01，停在S4。主库骨架、skills、四份有内容的核心资料已下发；四份全部设为更新需审核，由用户审批。private按禁读规则执行。新闻正式投递与调度关闭；准备接口不等于启用开关。

## 使用入口

- [主库README](vault/README.md)、[Agent规则](vault/AGENTS.md)、[分区README](vault/分区/Serendipity/README.md)
- [当前SOP](../../obsidian-personal-knowledge-current-sop.md)、[启停说明](operations.md)、[已定与待定事项](decisions.md)
- [目录映射](directory-map.json)、[手动提示词](vault/维护规范/手动调用提示词.md)、[代码与证据指纹](implementation.json)
- [本轮接入准备验收](../../audits/2026-12-01-formal-preparation/acceptance.md)

## 当前状态

仅新闻输入；研究关闭。新闻默认14天，收藏/引用/更正撤回链保护，清理由用户审核。新闻正常入口筛选和维护闭环为隔离验收，真实正式投递未启用。维护者使用现成Codex，用户无需逐篇发任务。

真实V2只读动态图已在三张行情页实显；34份历史版本/索引已安装D盘，离线回查通过。服务只手动启停，当前停止。新归档按完整指标数据变化去重，JSON完整、Markdown简短；旧历史保留。实际新行情入库到曲线变化仍待补验。

安装清单和历次JSON回执是当时不可变基准，不代表当前页面哈希；最新四页审核属性见本轮回执。候选vault是规则模板，真实正文继续以主库为准，不整包覆盖主库。


接入准备：目录/字段/版本和关闭边界通过。六源时间契约已核实，隔离副本标准化完成；真实103条仍有日级日期/缺正文/字段不完整，未声称可正式投递。见[最新时间验收](../../audits/2026-12-01-news-time/acceptance.md)。正式数据库、投递和调度均未改变。


日级准入更新：隔离区允许YYYY-MM-DD并保留精度/区间，不补造瞬时。正常入口以冻结元数据重放并实际补齐官方PDF2件；实时Relay格式错误仍待排查。独立Agent完成55候选→10投递→8不改/2待审，0采纳。正式根写入未启用。见[最新回执](../../audits/2026-12-01-day-news/acceptance.md)。


实时Relay状态（2026-12-01）：anns_d/news/cctv_news均返回HTTP200/string404。本地错误识别已修复为endpoint_not_found，正常入口实测仍失败。需供应商服务恢复或当前接口文档，未改URL/凭据、未重跑旧维护闭环，正式投递关闭。见[最新排查](../../audits/2026-12-01-relay-live/acceptance.md)。


AKShare央视实时独立验证（2026-12-01，S4）：正常window入口禁用历史读取，实际联网15条→隔离库→Agent自主2投13不投→维护1不改/1待审，0采纳，四页不变。Relay单项阻点保留，不阻塞此来源。正式投递仍关闭。见[最新验收](../../audits/2026-12-01-akshare-live/acceptance.md)。

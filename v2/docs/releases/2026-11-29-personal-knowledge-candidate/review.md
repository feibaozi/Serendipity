# 候选包工程复审

2026-11-29。范围为候选文档、显式 payload 清单、配置语义和实现指纹。未访问 D 盘，未遍历主库根或 private；未执行启用、正式维护、进程重启或安装。没有复跑既有业务用例，没有实际安装。

## Findings

### 已修正 P2：独立审核提示词缺少权限规则入口

位置：`vault/维护规范/手动调用提示词.md` 的“执行我的审核决定”。

原文：“把相应段落交给现成 Agent”；该段从“我已审阅【提案相对路径/编号】中的【具体差异】”直接要求核身份、原文与基准。

注释：初审时该段未要求先读根 AGENTS/README，也未携带 private 禁读、禁止根递归与经链接进入的规则。本项已先通知主 Agent，由主 Agent 修改。复审确认现已补入“请先读 D:/个人知识库 的根 AGENTS.md 和 README.md，禁止读取或列出 分区/private/，禁止主库根递归搜索，也禁止经链接进入”，并将提案限定为“本库”。具体差异批准及基准变化重新提审的约束保留，问题关闭。复审者没有修改 payload。

## 已核对

- `payload-files.json` 共23文件，与安装写入清单逐项一致；只按该清单读取 vault 文件。安装计划明确只删除四张旧卡，保留未列文件与 private，现场差异需安装时复核。
- `directory-map.json` 与 `vault.json` 的 zones 一致。入口为 `入口区/Serendipity`，内容为 `分区/Serendipity`；五个分区 skill 路径均相对 content，符合 `vault.config()` 的拼接语义。创建 skill 由根 README 独立导航，当前 pages/关注主题为空。
- 六份 SKILL.md 的 YAML frontmatter 均可解析，name/description 有效；五张分区卡与一张通用建档卡均在显式清单内。
- 根规则明确 private 后代、大小写、别名/链接及禁止先递归根后过滤；普通页仅改维护段、重点整页改动由用户审核，开发批准仅限隔离副本。一次维护提示词覆盖这些核心边界；建档提示词要求先读根规则且明确 private 禁读。
- 筛选的项目内审计/临时根限制及 synthetic 材料要求属真实代码约束；正常工作流还以两个实际环境变量控制候选入队。文档没有把 synthetic 开关描述为正式根启用方式。直接调用 selection/queue 的命令依靠根和材料校验，不额外要求进程环境开关；环境变量控制的是业务集成入口。
- `live_chart.py` 固定查询 `source_id='synthetic/live-chart'`，标题与响应均标合成，启动须显式传 database/archive/library。候选图表 JSON 不被服务读取，正式适配未完成的说明准确。
- 停用脚本最新版本以 `Remove-Item Env:` 删除当前进程的 ROOT/SYNTHETIC 两项环境；既有进程保留旧环境的说明准确。读取了主 Agent 的 `disable-probe-initial.json`（旧实现失败）和 `disable-probe.json`（修正后退出码0、子 Python 继承停用环境），没有重复执行探针。候选 JSON 的 enabled/status 字段不是实际运行开关，文档已明确区分。复审者未运行停用脚本。
- `implementation.json` 中10份实现和5份既有证据的 SHA-256 与当前文件逐项匹配。这里只校验指纹并静态核对相关代码，未将旧验收等同于本次重测。

## 结论

候选包如实表达未安装、未启用、正式筛选和图表适配未完成的边界；映射、技能 metadata、手动提示词和停用说明核对通过。已报 P2 经修正复核关闭，当前审阅范围内无未解决实质问题。此结论不代表批准下发或正式业务验收。

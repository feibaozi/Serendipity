# 候选包核验回执

**当前状态（2026-11-30补记）**：四张核心资料现有带截止日、静态观察、来源链接和条件判断的首次基线；创建 skill 规定后续建档也须完成这一步。基线与原文链接本轮已应用到D盘对应公开页面，不保存来源副本。正式新闻投递、图表数据绑定和调度仍关闭，S5未进入。详细验收见[核心资料基线回执](../../audits/2026-11-30-core-material-baselines/acceptance.md)及[增量下发记录](installation-supplement-2026-11-30-core-baselines.json)。

初次下发记录：2026-11-30，候选包按用户决定更新27份主库文件、六项skills、四个关注对象、新闻端输入和14天留存规则。四张核心资料当时为空白用途骨架；图表候选指标已登记，数据源与绑定为空。此状态已由本轮基线补齐覆盖，不改写初次下发的历史记录。

安装前按原初始骨架20份公开文件显式清单核对，指纹全部一致；随后应用27份明示白名单文件并核对目标哈希。四张旧skill卡按清单移除，private 未读、未枚举，未列路径保留。下发仅更新文档与映射，不启动新闻/研究投递、真实图表或调度。

[安装后机器核验](verification.json) · [安装后输出](postinstall-validation-output.txt) · [安装前核验](preinstall-verification.json) · [安装前输出](validation-output.txt) · [D盘基线](live-baseline.json) · [安装清单](installation-plan.json) · [文档下发回执](installation-receipt.json)

核验检查包含路径约束、private排除、JSON映射、四张核心资料页和维护标记、六份skill的YAML和名称、默认关闭配置、实现代码和证据指纹。当前候选页还核截止日、非空基线、原文链接和手写保护标记。`verify_candidate.py preinstall` 用于初次下发前的旧基线；`verify_candidate.py installed` 按显式清单核安装后目标与删除的旧卡，并核本次五文件增量；均不扫描private或根目录。

[新会话工程复审](review.md)发现独立审核提示词缺少根规则与private边界，已补齐并复核关闭。后补的能力边界表与技术缺口由主Agent核对代码与原证据，未将其当成正式能力已实现。

停用脚本首次.NET置空探针仍观察到PowerShell Env条目存在，已改为显式移除这两个应用变量；在使用虚拟值的独立PowerShell中测试，随后启动的Python确认两项均不存在。探针未改系统环境，也未重启正式服务。

[首次探针及修正](disable-probe-initial.json) · [修复后实际回件](disable-probe.json)

当时没有复跑已通过的业务闭环、图表或语义判断；复核范围为候选文档整合、用户决定落地、路径及配置核验。自动筛选受合成根限制，动态图使用合成源；正常新闻更正撤回映射当时尚未完成。当前状态见下方S4补验。

当前S5未进入。安装回执见 [installation-receipt.json](installation-receipt.json)。桌面Obsidian未打开检查；程序仅核对Markdown目标与链接。Obsidian官方[Excluded files说明](https://obsidian.md/help/settings)限制搜索、图谱、反向链接等展示，但没有声明阻止应用读取文件；因此未将其当作private禁读保证。正式投递、图表绑定和调度继续关闭。

## S4 新闻更正/撤回关系补验（2026-11-30）

更新覆盖 `source_scope` 的入口/筛选双重门控、研究在载荷读取前跳过、正常新闻钩子排队，以及新闻更正/撤回所需的精确 `source_relation` 和追加式关系回执。程序针对测试17项通过。两次全新维护会话均自行选中合成黄金更正的旧版并生成保护页提案；首轮缺精确 Markdown 回链未采纳，补充通用链接规则后第二轮提供可解析的旧版/更正版链接。第二轮差异由 Codex 仅在合成隔离副本验收采纳，手写段外与历史记录保持不变。见[完整回执](../../audits/2026-11-30-news-correction-scope/acceptance.md)。

候选 `vault` 中的精确版本链接规则、新闻准入技能与分区说明已更新；随后按显式白名单同步到D盘并核安装后文件哈希。回执见 [S4 增量下发](installation-supplement-2026-11-30.json)。没有复制合成原件到D盘，也未启用正式投递、真实图表或调度。`private` 的系统级读取隔离仍未证明；S5仍需单独批准。

## S4 Serendipity V2 真实数据库图表只读接入（2026-11-30）

在隔离候选区新增 `serendipity-v2` 图表模式，按固定来源只读查询GC、CL、沪深300、A股宽度和美国DGS10。用真实V2库验证五路HTTP数据端点、ECharts资源、近1年/5年、内容指纹快照、索引幂等、质量过滤空值断点和SQLite写保护；DB文件大小/修改时间无变化。数据有效截止日较旧或指标不可得时明确展示，不用其他口径替代。程序详情见[验收回执](../../audits/2026-11-30-serendipity-db-charts/acceptance.md)。

候选页已加入动态图与来源限制，候选区配置仍标记未启用。将差异写到D盘公开页面的动作被自动审批审查拒绝，未绕过；目标页只作哈希预检，D盘没有写入。精确路径、旧哈希与候选哈希见 [图表差异提案](installation-chart-supplement-2026-11-30.json)。private未读未枚举，S5、新闻投递与调度不变。真实Obsidian主库实显未验，需用户单独批准下发后再验。

## S4 首次核心资料基线（2026-11-30）

依据用户新判据，更新四份核心资料与创建 skill；逐个重读D盘目标并冻结旧哈希，确认仍是未含手写改动的原骨架/旧 skill 后，只更新四页与该 skill。保存来源原文标题、URL和日期，没有把原文下载到主库。安装差异和目标SHA-256见 [核心基线增量下发回执](installation-supplement-2026-11-30-core-baselines.json)；`verify_candidate.py installed` 复核27份安装清单目标、5份本次增量目标和关闭状态。候选区94个Markdown链接无本地断链，详细结果见 `verification.json`。创建 skill 的 `quick_validate.py` 通过。未触及未列公开路径或private。




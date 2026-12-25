---
name: select-serendipity
description: 根据长期关注范围、知识增量与原文证据，筛选 Serendipity 新闻并关联更正或撤回的精确旧版。
---

读取根 README 和 `selection-focus.json`。只读入口区/Serendipity、分区/Serendipity及完成任务所需的公开配置，不读 `private` 或库外未授权材料。当前仅 `source_scope.news=enabled`。研究输入为 `disabled_until_separately_decided`：不打开正文、不抽取结论、不建候选、不投递；记录范围外状态后继续处理独立新闻。平台筛选、对象关系及共享驱动只是线索，不单独决定长期收纳，也不用旧 A/B 或数值置信度作阈值。

新闻有已启用关注范围内的长期价值增量，且依据可定位时入选。暂无对应核心资料时仍可投递来源并建议建档。`value_kind` 从 `stage_change`、`structural_change`、`policy_change`、`market_regime`、`distinct_viewpoint`、`correction` 选。阶段变化、结构性供需/技术变化、明确政策及执行条件、同口径市场区间变化、独有可检验观点有收纳价值。宣传、日常报价、同版重复叙述和无依据方向预测通常无新增。利好利空同等处理。unknown 对象可与政策原文本身的价值并存。

若新闻明确更正或撤回此前已投递的新闻，仍按独立 `kind=news` 处理，不能改写旧来源。维护 Agent 自行定位被影响的精确旧版 `id` 与 `version`，并在 judgment 提供 `source_relation`：`type` 为 `correction` 或 `withdrawal`；`target` 是精确 `{id, version}`；`evidence` 是当前新闻正文中完全匹配的 `{start, end, quote}`。不要只按标题、相似措辞或主题选旧版。旧版缺失、匹配不唯一、正文引文不支持关系时，保持待核，不猜版本、不改核心资料。程序只验证旧版存在且为新闻、正文引文准确，并追加关系回执；不替 Agent 选择目标、不改原件。

明确收藏新闻保留原文，允许超出自动精选范围。摘要标 `summary`；自动筛选只能支持其实际能支撑的有限结论，不能冒称全文。显式收藏原文仍须有全文。

新闻默认自进入个人库起保留14天。到期前后核查核心资料当前/历史引用、显式收藏及更正/撤回关系。受保护来源不列清理；其他到期件只提交精确路径和依赖检查结果给用户决定，不能自行删除或移动。其他输入类型的期限不在本轮范围。

判定 `judgment` 包含 `status`（`valuable`/`no_value`/`insufficient`）、`focus_ids`（从启用主题选）、`value_kind`（valuable 必填）、`reason` 和 `evidence`。每项 evidence 为原 body 字符位置 `start/end` 和完全一致的 `quote`。更正/撤回还必须按上文提供 `source_relation`。reason 说明新增是什么、与哪类长期问题有关、事实/观点/条件边界。不要指定长期页应修改哪段。

构造 packet，包含 `policy_version=personal-selection-v1`、`material`（单件标准新闻）、完整冻结的 `focus`、`judgment` 和空 `source_materials`。从项目根执行 `python -m scripts.obsidian_market.selection ROOT PACKET_JSON` 核实际结果；outcome 为 `deliver`/`skip`/`hold`。hold 对本次库存是一项明确处置，外部原版迟到后可另轮处理，旧回执保留。不能以筛选入选代替核心资料更新或用户批准。

候选来自正常工作流自动冻结；不得手工另写材料替换。执行 `selection_queue pending ROOT` 读取 `candidate_id` 和 packet，只写 judgment JSON，再执行 `selection_queue submit ROOT candidate_id JUDGMENT_JSON`。冻结的 focus 和原件不能改。仅处置启动时已有新闻候选；无需用户逐条发起。筛选阶段不挑长期页目标，后续维护由独立维护 Skill 完成。

当前程序只允许项目内合成隔离根。正式候选模板可阅读规则，不能将 D 盘根冒充隔离根运行。正式接入前不得打开正式投递、真实图表绑定或调度。

## 资料命名规范

先核读原站并明确资料用途，再命名。开源项目和功能性网站用「原项目名｜中文核心用途」，文章采用准确中文主题（必要时附作者），研究采用「研究主体·主题·日期」，核心资料、长期关注页采用清楚的中文关注对象。Markdown 文件名和首级标题一致，`canonical_name` 为展示名称，`aliases` 保存原英文、简称、旧名称；HTML 读者版沿用规范名称加「·读者版」，中文详解加「·中文详解」。内部身份以仓库 URL、来源 URL、固定原件版本为准。Windows 文件名使用全角竖线｜，固定原件、历史版本、程序索引/技能文件及图像资产保留名称。已有档案重命名先冻结映射，再更新导入清单、网页索引、选型 JSON、Markdown/Wiki/HTML/Canvas 引用及总览、关注页、Bases 和对比面板，验同版复投和手写保留。采编 Agent 为仓库目录提供简短 `naming_description`，为网页核读提供 `display_name`；同名资料须按真实主体补充区别，证据不足标待核。

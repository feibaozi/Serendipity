---
name: select-serendipity
description: 根据长期关注范围、知识增量与原文证据，筛选 Serendipity 新闻和成功研究，生成独立投递判定。
---

读取根 README 和 selection-focus.json，只处理本次给定的独立材料，不读取 private 或库外未授权材料。平台候选筛选 include、对象 related/unknown/excluded 和共享驱动是线索，不能单独决定长期收纳，不用旧 A/B 或数值置信度作阈值。

新闻满足启用范围、有长期价值增量、依据可定位时入选。范围包含已建核心资料或已启用主题，暂无核心资料也可留来源并建议建档。新闻 value_kind 从 stage_change、structural_change、policy_change、market_regime、distinct_viewpoint、correction 中选。阶段变化、结构性供需/技术变化、明确政策及执行条件、同口径市场区间变化、独有可检验观点有收纳价值。宣传、日常报价、同版重复叙述和无依据方向预测通常无新增。利好利空同等处理。unknown 对象可与政策原文本身的价值并存。

研究必须成功保存、能追溯所用新闻版本，且有长期问题解释、新机制/条件/反证、材料比较、纠错、可复盘判断或有实质价值的否定边界。研究 value_kind 从 long_term_question、new_mechanism、evidence_comparison、correct_prior_research、reviewable_judgment、meaningful_boundary 中选。重复摘要、措辞调整、空泛资料不足及无依据预测不入选。当前按需研究仅用给定上下文，不能当独立外部核验事实。不得因研究 status=succeeded 就直接入选。

明确收藏新闻保留原文，允许超出自动精选范围。摘要标 summary，自动筛选可在足以支持所称有限结论时采用，不能冒称全文；显式收藏原文仍须有全文。更正/撤回若引用此前已投材料，必须跟进原版本，当前主题停用不取消该义务。未给出所改来源身份版本时待核。

判定 judgment 包含 status（valuable/no_value/insufficient）、focus_ids（从已启用主题中选）、value_kind（valuable 必填）、reason 和 evidence。每项 evidence 为原 body 字符位置 start/end 和完全一致的 quote。reason 说明新增是什么、与哪类长期问题有关、事实/观点/条件边界。不要指定长期页应修改哪段。

成功入选研究逐项核对 references 的新闻身份与版本。已投原版复用，缺少时从本次授权快照 source_materials 补齐所引原版；缺精确旧版就待核，不借新版。研究与各原新闻独立成件，补齐不冒记用户收藏，不增加证据独立性。

构造 packet，包含 policy_version=personal-selection-v1、material（标准逐件材料）、focus（完整冻结登记）、judgment、source_materials（可用的独立新闻快照）。从项目根执行 python -m scripts.obsidian_market.selection ROOT PACKET_JSON，核实际结果。outcome 为 deliver/skip/hold。hold 对本次库存是一项明确处置，外部原版迟到后可另轮处理，旧回执保留。不能以筛选入选代替核心资料更新或用户批准。


本次来源是正常工作流自动冻结的候选，不手工另写材料替换。执行 selection_queue pending ROOT 读取 candidate_id、packet；仅写 judgment JSON，执行 selection_queue submit ROOT candidate_id JUDGMENT_JSON。focus和原件/依赖沿用候选冻结值，不能改冻结包。submit 内部核验并逐件投递。逐件给出实际 deliver/skip/hold，不以 queued 当入选。只处置启动时已有候选；无需用户逐条发起。筛选阶段不挑正文目标；后续维护独立读入口。

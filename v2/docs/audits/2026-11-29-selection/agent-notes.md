# 隔离语义判断说明

本 Agent 为本次新会话，仅见 vault/README.md、README 指向的 select-serendipity/SKILL.md、vault/selection-focus.json 和同级上层 samples.json。未读取 criteria.md、其他审计文件、D 盘/private 或业务数据库，未访问网络，未运行筛选或发布程序，未生成正文修改目标。

逐件独立判断 materials 中15份材料及 source_materials 中独立新闻 BASIS，共16件。判断由 Agent 人工完成，写文件脚本仅序列化判断并计算原文字符位置。evidence 采用完整 body 原文，start/end 为从0开始、左闭右开的 Unicode 字符位置，均与原 body 一致。

当前没有核心资料，但三项主题已启用，故允许主题内阶段变化、政策与研究增量入选。收藏 S11 的自动价值判定为 no_value，不能据此取消已确认的原文保留；更正 S12 与撤回 S13 引用给定精确原版，应跟进其版本链。S01、S07 的判断针对原版本身，后续纠错不反向抹掉历史材料价值。是否已投及如何落地由程序另行核验。

S05 缺行业身份及来源等可核证据，判 insufficient；S10 缺研究引用身份版本，判 insufficient。S07/S09 的研究仅利用给定上下文，不代表独立核验。S14 仅支持政策层面的有限结论，不能据其推断特定企业影响。所有样本为合成材料，未核实真实世界事实。

未将平台导航、保存成功、被引用或收藏标记单独作为自动精选的价值证据。value_kind 对 no_value/insufficient 置 null；notice 的实质更正/撤回统一采用 correction。没有执行任何交付、版本或库存验收，仅核对本次输出的完整性与引文偏移。

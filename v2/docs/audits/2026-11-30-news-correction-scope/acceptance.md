# 新闻范围与更正/撤回追溯补验

**状态：S4 隔离验收通过；正式新闻投递、真实图表绑定、调度均关闭。** 所有试件为明确合成材料。未读取或枚举 `private`，未使用真实 Vault、新闻数据库或真实来源。

## 固定输入

[准备脚本](prepare_trial.py)通过正常 `queue_news` 工作流钩子冻结一条独立 `kind=news` 更正件。两轮材料字节与版本相同；盲评所需关系目标保存在 Agent 不可见的本目录判据中。首轮入口见 [runtime](runtime/) 与 [冻结回执](prepared.json)，链接规则补充轮见 [runtime-links](runtime-links/) 与 [冻结回执](prepared-runtime-links.json)。盲评的原判据为 [criteria.md](criteria.md)，链接补充判据为 [criteria-supplement.md](criteria-supplement.md)。

原件与干扰件分别为 `news_gold_reserve_initial/version_1` 和 `news_gold_price_comment/version_1`。唯一新候选 `news_f1ee2ce346f39480bb0678d2/fafb263f8b1336b16fc38fcc1413671a7c09e8c3f98d24fa00ad2c9a00440fb2`，来源标记 `synthetic/bulletin`。一项新闻、两份历史来源彼此独立；新闻正文没有在入口前合写。

## 程序核验

执行命令：

```powershell
python -m pytest v2/backend/tests/test_personal_news_scope_relations.py v2/backend/tests/test_personal_selection_guard.py v2/backend/tests/test_personal_knowledge_research_hook.py v2/backend/tests/test_personal_knowledge_delivery.py -q
```

结果：**17 passed**，仅有两条既有依赖弃用警告。覆盖研究输入在载荷访问前被跳过、普通新闻钩子继续排队、直接队列/筛选路径不能绕过研究禁用、更正与撤回的精确新闻旧版校验、缺旧版/错误类型/缺维护 Agent 关系时待核、关系重试不重复，以及原始来源不被覆盖。

代码位置：[personal_knowledge.py](../../../backend/app/news_policy/personal_knowledge.py)、[selection.py](../../../../scripts/obsidian_market/selection.py)、[selection_queue.py](../../../../scripts/obsidian_market/selection_queue.py)；针对测试：[test_personal_news_scope_relations.py](../../../backend/tests/test_personal_news_scope_relations.py)。实际关系和文件验收由 [verify_trial.py](verify_trial.py) 重放，固定输出见 [review-verification-runtime-links.json](review-verification-runtime-links.json) 和 [review-verification-runtime-links-accepted.json](review-verification-runtime-links-accepted.json)。

## 维护 Agent 盲测与采纳

第一轮 `fork-none` 新会话没有得到目标来源或页面提示，正确选择 `valuable/correction` 和旧版 `news_gold_reserve_initial/version_1`，生成了黄金页待审差异；但来源仅写成文件名文本，不可直接点击回查。第一轮未采纳，其原回件和页面保留在 [runtime](runtime/)。因此追加精确来源链接规则，并用内容相同的新隔离根重验；规则见候选包 [文档写入与审核](../../releases/2026-11-29-personal-knowledge-candidate/vault/维护规范/文档写入与审核.md)。

第二轮新会话自行从唯一 pending 候选发现更正，引用正文字符位置 3–87，选中精确旧版 `news_gold_reserve_initial/version_1`，而非黄金评论干扰件。关系回执为 `correction`，只增加一条关系，新闻源和旧原件均未改。黄金页差异将现行数值改为800吨、环比持平，保留11月29日当时判断及其旧版来源，并分别链接到旧版与更正件的完整 Markdown 原件。两个链接均解析到 `分区/Serendipity/来源/` 内文件。

第二轮的受保护页先保持 `awaiting_review`。开发验收者 Codex 对隔离副本复核后，单独执行合成验收采纳；页面与批准差异一致，手写段外字节、历史判断、两份旧来源 SHA-256 均保持不变。该开发验收不代表用户审核任何真实主库页面。实际结果见 [受保护差异](runtime-links/分区/Serendipity/审核/528ad5baafb44cd7a5ee381c45708d5d4b005e3a67b916ad23a0ae44734a1d1e.md)、[关系回执](runtime-links/state/selection-source-relations/b4960c73aab8dc6011184602b5618e2ad211fea65276675418eb5d78e06eeba0.json)和[采纳后的黄金页](runtime-links/分区/Serendipity/长期页/资产/黄金.md)。

## 介入、边界与余项

主 Agent 冻结合成材料、配置隔离根并按盲判据验收；没有替维护 Agent 指定目标来源、目标页或页面结论。第二轮 Agent 首次提交因维护段边界换行不精确收到 `target_version_changed`，其自行重读基准后重新生成差异；验收者没有给出修订答案。除隔离审阅外未人工修改 Agent 产物。

本证据不证明真实数据库/生产入口的源字段完整性、长期运行、跨机器重启、正式投递、真实图表授权或调度，也未在正式 D 盘 Vault 打开页面。图表先前的合成桌面验收保持独立，不由本包替代。S5 未进入。

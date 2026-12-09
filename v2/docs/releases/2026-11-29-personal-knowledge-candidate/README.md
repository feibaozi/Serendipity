# Serendipity 统一正式接入候选包

2026-12-01｜有限S5单次试运行已完成并关闭，持续投递与系统调度未启用。主库为 D:/个人知识库，现成Codex手动维护；四份核心资料已有基线，全部由用户审核更新，private按禁读规则执行。本包不授予超出用户本次单日/20条的运行权限，不整包覆盖主库。

## 交接入口

1. [能力与证据边界](capabilities.md)：AKShare实时闭环、Relay阻点、动态图与历史能力。
2. [启停与配置](operations.md)：当前关闭状态、只读检查、手动图表命令及停止处理。
3. [用户审核流程](user-review.md)：提案、批准、拒绝与基准冲突。
4. [正式启用前清单](formal-readiness.md)、[用户已定与待定](decisions.md)。
5. [目录映射](directory-map.json)、[主库README模板](vault/README.md)、[分区README模板](vault/分区/Serendipity/README.md)、[手动提示词](vault/维护规范/手动调用提示词.md)。
6. [当前核验方法](verification.md)、[实现及证据指纹](implementation.json)、[当前SOP](../../obsidian-personal-knowledge-current-sop.md)。

## 当前结论

AKShare央视正常实时窗口已在隔离库走通：2026-11-30实时取得15条，Agent自主2投13不投；维护接手1不改、1差异待用户审核，0采纳，四页不变。[实证回执](../../audits/2026-12-01-akshare-live/acceptance.md)。未mock或重放供应商响应，日级日期未伪造时刻。该实证是有限样本，不是生产长期稳定性或全新闻覆盖证明。

Relay仍为单项阻点：三个现有端点HTTP200却返回字符串404，本地已准确报endpoint_not_found，实时取数未恢复。[阻点回执](../../audits/2026-12-01-relay-live/acceptance.md)。其失败不阻塞AKShare候选，但不得自动替换来源、沿用Relay身份或记作Relay成功。

候选vault是规则模板；真实正文、用户手写及历史以主库为准。历史安装清单/回执保留当时哈希，当前候选核验不拿旧安装哈希覆盖现在页面。隔离原件、测试批准和待审差异均不自动迁入D盘。


[获准有限S5回执](../../audits/2026-12-01-s5-akshare-trial/acceptance.md)：15候选，独立Agent筛1投14不投；D盘1原文、1差异待用户审核、0采纳，四页不变。单次入口已关闭，下一批不继承本次批准。

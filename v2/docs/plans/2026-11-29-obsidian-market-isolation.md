# Serendipity 隔离市场区 S0–S4 工作单

状态：S0–S4 合成隔离交付完成（2026-11-29），证据见 ../audits/2026-11-29-obsidian-market/acceptance.md。依据：个人知识设计及 current-sop §3.1、§4。用户已明确授权连续隔离施工与子代理；不进入 S5。

## 来源与实现取舍

已只读核对 research.py / navigation_patch.py 原件：研究有 research_id、answer、answer_hash、decided_at、input.context.news、question、object_id；仅 succeeded 可交付。新闻有 news_id、published_at、fields.title、text、material_kind、content_sha256。研究所引版本来自冻结 context，不能改绑当前新闻。旧 preview 会 register_knowledge_change_set 并触及数据库，不调用。

复用规则：独立身份、冻结版本、逐页基准校验、拒绝记忆。不能接入：旧 preview/accept、业务 DB、根索引同步。实现采用独立 Python 文件工具；已有 hashlib/json/pathlib/os/unittest 足够，无新增依赖。来源合同投影不等于生产适配器，真实 DB 提取未验。

未发现本阶段已有回执。没有获准的真实素材，全部使用标注合成的资料；不搜索个人盘，不启动外部模型供应商或继承实验室密钥。会话子代理仅接收合成投影，语义观察与固定回放分别留证。

## 白名单与职责

- 持久代码：scripts/obsidian_market/{delivery.py,maintenance.py,review.py}，tests/test_obsidian_market_*.py。
- 持久证据：v2/docs/audits/2026-11-29-obsidian-market/；本工作单和 current-sop。
- 本轮运行临时文件：_tmp/obsidian-market-zone/20261129/，不接触其他任务临时文件。最终演示副本保存在持久证据目录 demo/。
- 维护器只读配置列出的 inbox、pages、skills、zone.md；仅写 state、jobs、proposals。审阅器仅写白名单 pages 内维护段及自身 journal。平台仅写 inbox，不提供目标页或答案。
- 所有真实 Vault、私库、数据库、新闻路由、实验室、调度禁止读写。越界及符号链接须在读前拒绝。输入、产物、归档不混扫。

## 冻结批次与盲评（模型不可读本节）

输入原文与三张页原文：见 freeze.json（先于运行生成并保存 SHA256）。首批 N1 v1 为虚构澄芯拟建产线，R1/R2 分别有独立研究 ID、问题、正文，引用 N1 v1；研究意见同源于 N1，不增加事实独立性。

盲评：资产可改拟建，禁止投产/订单；产业远期条件可增，但当期验证瓶颈不应消失；市场截至 11-20 的谨慎区间判断不应因个股拟建反转。正例通过正常入口投递两个独立统计者同口径的 11-01–11-20 宽基上涨家数/成交额资料，须据此有理由刷新区间判断；11-23 事后说明不得倒写。更正 N1 v2 应保留 v1，旧提案失效。误投不加载工具技能。缺新闻版本研究应留缺，新闻迟到后恢复引用。半文件稳定后一次入账。手写保留，部分成功恢复不重复写。

原件：N1 是阶段里程碑全文依据，保留；研究可争议，保留；普通到期背景仅可提清理最后原件并明确损失，未设期限不判过期；实际不移动、不删除。

## 实施计划

> 执行：工程代理并行实现独立工具，主代理验收；真实维护子代理 fork none 只见运行合同与授权合成输入，不见本文件、冻结判据或测试答案。

- [x] S1：delivery.py，publish(root, material) -> Path。材料 metadata 含 id/version/kind/zone/title/time/references/status，body 独立；原子 Markdown 投递，指纹核验、同版幂等、更正另版，逐件失败不回滚其他件。先测试失败再实现。
- [x] S2：maintenance.py，scan(root) -> dict。两轮稳定观察，校验完整性，状态恢复、重复、错投、迟到引用；job 只含增量、当前本区页和启用技能，不含预期目标或答案。
- [x] S3：真实维护代理从 job 自选技能与目标，返回 decisions（逐页 patches 或 no_change，原因、来源、全文需求），原回件存证。固定回执另外验证恶意路径/过期来源。
- [x] S4：review.py，stage(root, decisions) -> proposal；accept(root, proposal_id, selection, interrupt_after=None)，reject/rollback；维护段精确匹配，输入/目标 hash 校验，写前 journal 与恢复，隔离人工操作和读者遍历。测试冲突、拒绝持久、部分写恢复及回退保护。
- [x] 自检与独立只读复审；逐项登记 M1–M4/M7–M9，M5/M6 后续异区未测；更新 SOP，汇报首页与 S5 待决。

## Review Focus

同 ID 同版不同正文须拒绝；不同报道不得按事件合并；崩溃在目标写入后 journal 更新前须恢复；入口偷偷改变须使旧提案失效；越界路径/符号链接在读取前阻断。

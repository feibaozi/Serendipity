# 同题模型调用授权版本承接（候选）

状态：2026-11-28，只读工程设计；未冻结、未实现、未签发有效授权、未运行模型。此文件不续旧 TTL，不批准正式研究计算，不覆盖原始用户截止条件。新增工程验证仍用原 A–F 形状及固定供应方。

## 1. 已核事实与范围

当前用户 goal 明确：“实验室角色可按需多次使用 DeepSeek 官方模型。系统不设调用次数、轮次、token 或费用硬上限，不逐包请示。”同时限制：“仅外发已审合成材料和必要角色意见，不发原始序列、本机路径、验收答案或旧回件，不改新闻路由。”正式计算仍须具体计划、用户批准、明确启动；结项仍由用户决定。

根已核该 active goal，并保存[指令证据](../../../evidence/2026-11-28-research-lab-standing-model-instruction.json)：thread `01a21a78-ac49-7502-b59a-7119687310cd`，objective SHA256 `5fbd9da94edb8dccfe26725d8706ac13c8a80ce93b52d4a8b93bd8f9f5893a80`，`recorded_by='platform developer'`，`effective_grant=false`、`ui_approval=false`。这是用户指令的审计来源，不是用户点击 UI 的凭据、有效模型 grant 或外发材料。

现 `TeamObservationLimits` 已不限模型调用/token/费用/轮次，compute_attempts=0。`ChainCreate.ttl_seconds` 却是用户确认 body 的一部分，`team_authorization` 仅保存该 body/action/project 的 hash；不能认定所有旧到期值均为内部技术租约。只有与本项目、材料和操作范围明确相适用的站立指令，才支持按其范围签发新的模型调用版本；没有该来源时保原截止条件。

原场 `78318` 已有九张 returned，无 unknown；新 challenge dispatched 尚无模型票，原 owner 第四票 returned 尚未 intake。chain `f800fe29c7a34685b696e56941f020ba` 的原 expires_at 已真实经过。原九票、原 chain/grant/TTL/job/材料/授权均保持原样。此前完整 known 在到期前已精确返回；到期后不能用新发送资格冒充历史事实失效。该场不为本设计新增调用。

## 2. 最小方案与取舍

采用同 chain、同 job、同 review 的 **model-only 授权版本**。原 chain_id、成员、job_id、round_number、累计使用和业务事实不变。新 receipt 仅承接同范围模型调用，不把新版本当新研究题、新预算或研究方法。

不采用重建 chain/job：现票据 paid 祖先多处精确绑定原 chain，而且重建会割裂旧 unknown/returned、用量及任务。也不原地改 expires_at：那会消除原始同意/技术凭据的到期事实。无需新 DB、队列、依赖或通用权限框架；在现 metadata SQLite 内保存具体 append-only 记录，用现 Pydantic、SQLite 事务及 canonical/seal。

本片仅覆盖原 root project 的 `precompute_team:` 模型用途及现 DeepSeek 官方 route，`output_tokens/max_tokens/max_cost_micros=None`、单逻辑票 `max_calls=1`。单票防重不是研究调用次数上限。`published_result_review_v1:`、非 team/bounded chain、news 路由和正式 compute 继续现有规则；不因共享 `TEAM_MODEL_PURPOSES` 常量就自动获得本片承接。

## 3. 可信指令导入与 scope

新增具体模块候选 `app/research_lab/team_model_authorization.py`，消费可信已记录 source binding 及与之严格相等的 typed model-only consent，不开放接收任意 goal 文本、任意路径或 `confirmed_by` 字符串的 POST。生产模块不硬编码本次 thread、objective hash 或 evidence 路径；本次证据是下述通用来源的一件实例。

候选 ABI（conn 是既有 metadata SQLite 写事务；所有 row 均为 `{binding,event}`）：

```python
require_consent_source(conn, source_binding) -> row
record_model_consent(conn, project, review_version,
                     *, source_binding, consent) -> row
issue_model_version(conn, project, review_version, job_id,
                    *, consent_binding, expected_previous_binding) -> row
require_model_version(conn, project, review_version, job_id, binding,
                      *, purpose, current) -> row
model_version_status(conn, project, review_version, job_id) -> dict
```

来源仅两种明确记录：①正常 authenticated flow.owner 的初始 team-only 模型授权请求实际原件；②真实会话指令的内部人工审计转录 `source_kind='manual_developer_transcription'`。后者保存实际 thread/objective/原文SHA256/evidence字节SHA256/recorded_by/recorded_at 和三个 false 标志，必须明记开发者人工核过当前用户来源，不能假称自动认证或 UI 点击。可信导入发生在已有受信任写 coordinator，保存原始来源行后才返回 binding；它不能由任意 HTTP body 或指定文件路径创建。原文及哈希自洽只证明完整性，单独不能证明用户身份/同意。文件全文、thread、开发者记录及 hash 不进入模型 wire。

`record_model_consent` 只在上述两个受信任入口消费实际 source 行。typed consent 精确为 `{mode:'continuous_same_scope',model_purpose:'team_research',endpoint,model,root_scope,user_valid_until,formal_compute:false}`；它必须逐值对应来源已表达范围，不通过关键词/LLM 猜同意，不能只收 `approved=True`。`user_valid_until=None` 只用于明确持续同scope、未设用户截止的来源。根材料及目的地范围从真实 source/session/review 构建，不接受 caller 自选 hash 覆盖。正常 UI/ChainCreate 的新 team-only 请求可明确选这一持续模式，技术 `ttl_seconds` 与 `user_valid_until` 分开；该请求原件由真实 authenticated owner 记录。原请求没有此模式就不自动把旧 TTL 改译成无限持续。

`issue_model_version` 不收 caller 权限 body，消费实际 consent_binding，从 flow owner/session、chain 成员、当前 review/根材料独立核其适用范围。原78318可由本次真实goal的**人工开发者转录桥**建立新 consent 记录，不改旧chain、不追认旧UI批准。其他未来项目沿相同typed来源入口，不写本案例分支。fixture来源另标工程同意，不能冒真实用户同意。

版本事件字段候选：`op='team_model_version_issued'`、`protocol='team_model_authorization_v1'`、`chain_id/project_id/review_version/job_id/round_number`、`consent_binding`、`previous_binding`、`scope`、`issued_at/expires_at/issued_by`。`scope` 精确包含原 chain membership binding、原 team_authorization、root question/实际source身份/已审外发材料范围绑定、model endpoint/model、purpose_prefix=`precompute_team:`、现 TEAM_OBSERVATION_LIMITS、`formal_compute=false`。内部 hash 字段不能替代其实际原件核。

scope 以真实原问题/根source身份/已审外发材料边界为界，不把整个 `_context` hash、peer/notebook head 或内部能力schema当用户授权材料指纹。现 context 的目录、method_admission等系统投影需要按实际来源分类：根source/问题/已审材料内容变更须拒自动承接；同根生成的受控目录、能力发现、角色自拟方法/工具设计或peer意见属于内部进展，核实际来源与外发投影，不能据技术head变化要求新用户同意，也不能凭名称不变默许新材料。实际review变更仍受已有业务guard，不能在本片迁移旧任务。施工时从现 context 构造器列清根字段与派生字段，避免把全部materials/source_versions机械等比。派生内容完整provenance仍须核；新版本不把旧回件原文变可外发。

版本有效期采用现 ModelAccess 的技术凭据周期，不新增研究时限/调用上限配置；原用户明确的截止条件若仍适用，不能超过。实际周期取值在施工冻结时统一采用现有常量，不另冻两份时钟规则。已有有效同 scope 版本幂等返回；到期后以精确 `expected_previous_binding` 追加，防并发分叉，不改前版。导入与签发审计分开，签发者是执行既有指令的 coordinator，不记录成用户新批准。

撤回为同 namespace 追加 `team_model_authorization_revoked`，由真实停止入口记录当前原件，不能用普通 renew 消除。fresh 还须现 project closure/user_stop/scope guard；历史 current=False 只核已存来源、scope/身份及原件，不拿今天 TTL/撤回抹旧 paid。仅自然到期（含 reserve_model 因 expired 写出的停止事实）可由适用 standing 指令承接；其他停止理由不能泛化成到期。正式 compute 继续原 chain/plan/approval/start 守卫，不读此模型版本作许可。

## 4. ModelAccess 与 chain 的具体分支

保 `chain_budget.require_binding` 的成员/chain/round 身份语义。新增签发不是身份校验的旁路。

新 team grant 增加必需 `authorization_protocol='team_model_authorization_v1'` 和 `model_authorization_binding`，同时明存实际 review_version/job_id 供精确核对；route/prompt/packet/project revision/purpose/owner/chain/round 等现字段全部保留。grant 自身仍有 expires_at，不能长于所引用版本的技术有效期，max_calls 仍为 1。

`ModelAccess.authorize` 的 typed team 入口接该已存 binding，内部 `require_model_version(current=True)`，不是 caller 传 bool 即批准。`reserve_model/model_capacity_reason/before_send` 仅对此精确 protocol + team/root/purpose 分支调用版本 guard。新 team writer 缺 binding 必拒，不能“缺字段则按老规则”生成新 grant。其他 grant 类型原 `_gate`/预算/compute/news 行为不变。

`before_send` 对精确 grant 引用的版本重核（可新增具体 grant keyword，非 caller 任意 scope）；后来签发新版不会使仍有效的已领取前版凭据凭空失效，但真实撤回/关闭/材料变更/原 grant 撤销及到期均拒。网络前再次核 packet、route、task/assignee/wait、逻辑票防重。当前许可不缓存跨事务。

历史旧 grant 按其真实旧文档/已落 receipt/link/wire 封闭核验，不回填新 protocol/binding，不改旧 hash。新 grant 则必须精确引用实际版本；paid 祖先分别核各自原版本，不要求旧祖先都具有最新版本。保持同 chain，因此不新增跨 chain 续发能力。

原 `ModelAccess.invoke` 会先运行 provider guard 再查既有 receipt；业务 known 应沿现 `_known_reply` 只读，不用 invoke 冒充对账，不创建 ModelAccess/grant。若共享 invoke 的既有 receipt 路径需调整，只能在完整 payload/route/protocol/chain 身份验证后读原 receipt，fresh-capacity 不得前置挡读；这不是本片自动重试入口。

## 5. receipt_state：按逻辑票核全账本

当前已单独冻结最小只读 `Provider.role_unattempted(role,ticket,packet)->bool`，实际 dispatch、ticket公式、wire必须相等；查所有同逻辑ticket link/receipt以及匹配 grant 下的其它reservation。任何有发送原件返回False，misbinding可硬拒。unused grant没有receipt/link按 ModelAccess先持久reserve再transport的不变量可True，不改旧grant。它已实现且新两域真红→绿（见本节末），不等待授权版本实施。

后续如worker需要区分原因，可在此私核上增加具体内部 `receipt_state` DTO；这不是恢复的首片前置新框架。ticket 必须等域公式，wire 必须从 exact saved dispatch 独立重建。扫描该逻辑 request_key 的所有 chain_model_links、model_receipts 以及精确 purpose/packet_hash 的 model_grants，包含未 link 的 receipt、无 receipt 的 grant；不能只以 known=None 或单条 link 判未发。

返回内部 DTO：`{state,ticket,wire_hash,attempts,grants}`。attempts 为精确账本指针/状态，grants 为匹配 grant 指针/撤销/到期/耗尽状态；不外发 raw。state 的处理如下：

| state | 精确条件与动作 |
|---|---|
| `unattempted` | 无该票 receipt/link，匹配 grant亦无任何reservation。unused grant本身不是发送。仍不等于发送许可，另过 current grant/任务守卫后才能原票首次 send。 |
| `pending` | 实际 unknown或有其他确切未结 reservation；原票 known/核对，禁止换号/换票/换授权重发。独立票继续现有独立准入。 |
| `returned` | 唯一严格配对的实际 returned，无 breach；调用原 known 精确返回并 intake，零新 grant/send。 |
| `unsuccessful` | 实际 rejected/breach；保原状态走原业务/对账路径，不当 unattempted 自动再发。 |
| `conflict` | 多个实际 attempt、link/receipt 缺件、跨 chain/role/wire/票错配；安全拒并保具体诊断，不能靠新版本消除。 |

同逻辑票多次实际尝试不因只选 latest 而隐藏。检测与发送 reservation 在现 coordinator 锁/ModelAccess BEGIN IMMEDIATE 下再次核；已停旧coordinator不能与新服务同锁并行，不能把这个布尔值当跨时刻clearance token。分类本身不授grant、不自动撤旧grant。新 `test_team_role_unattempted.py` 两域首次缺接口红5.20秒→仅复两绿4.88秒，核unused grant可首发、unknown/rejected/returned/孤receipt/link均非未发、假ticket/packet拒，分类SQL不变且authorize/invoke/send哨兵；固定付费lead仅fixture前置，不是本片真实研究调用。日志根 `_tmp/role-unattempted/{red,green}.log`。

## 6. worker 与正常恢复入口

将现 worker `_binding` 拆成两具体接口，不保旧歧义分支：

```python
_job_identity(root, row) -> chain  # 原 jobid/owner/project/review/chain/mode/成员精确核
_job_send_authorization(root, row) -> version_row  # 本题 fresh 模型资格
```

known/read-only wake用 identity，不要求 live TTL/新额度。外层原current review/项目身份边界本片不泛化：review已变或closed时由明确历史reader核原件，不能借 intake应用到已关闭/换题业务。正常 intake 的实际业务 finalizer继续自己的 current/open 守卫。

startup/maintenance接原 job，先核原 claimed/dispatched：returned 先原票 intake；pending 只 known；conflict/unsuccessful 保原状态。unattempted 才在 write coordinator 内签发/领取当前模型版本，然后以原 packet/ticket 首次发送；不得重新 dispatch、制造新 request/new assignee 或重做 lead。`round.begin resume_existing` 不能再仅把 known 非 None 加入 resumed 后跳过其它 dispatched。

只读 pending/wake/status 不签发版本、不导入指令、不建表。维护写路径可在实际需要首次 send 时幂等确保版本。claimed unknown首先保原票，即使新消息/版本已出现也不生兄弟票。待审批 plan、formal compute/start、关闭与用户反馈走原入口；模型版本只支持研究角色既有工作机制。窄role_unattempted可以先闭合现有效授权下的无票恢复红，不冒称已解决到期承接。

## 7. 最小验收与已有红

C `test_team_dispatched_role_resume.py` 首批已终态（5.83秒）：无票 dispatched 分支真红，原 packet恢复被跳过、calls0、仅 paid lead1；真实 OSError unknown分支绿，原两条 receipt/票/dispatch不变且零重发。只复无票失败节点，不重 unknown绿。报告在根 `_tmp/sop-dispatched-role-resume/red/`。这是恢复来源红，不是授权版本已验。

下一验证先 domain：可信导入不等于grant、伪指令/hash/错项目/错scope拒；原显式TTL无适用站立授权拒；同 scope 技术到期仅追加版本、旧行逐字不变；typed team reserve/before_send确用新版本，非team/compute/news守卫不变；撤回/关闭/材料变化拒。当前时间用现时钟可控注入，新建工程源短租约，绝不改旧场TTL或把测试时钟说成自然到期。

再唯一正常固定供应方链：实际 returned 落账后凭据到期，正常新 lifespan接同 job，先旧 known/intake，再让确无票的 dispatched helper按原 packet/ticket首次 send，最后同题真实交付。核每张旧票一次、新票仅所需一次、原用量/原件不重置、0真实模型/正式计算/用户模拟批准。真实当前 goal的导入路径单独记平台工程承接，不把 fixture授权说成真实用户点击。

原78318只在该通用机制验收后决定是否以真实站立来源接回；本候选未执行恢复，不能预写其成功。

## 8. 建议单写归属与尚待冻结

| 归属 | 文件/责任 |
|---|---|
| B | 新 `team_model_authorization.py` 可信来源/版本 receipt 与新域测试；`chain_budget.py` typed team model gate，保compute/non-team原规则。 |
| A | `model_access.py` 新 grant版本绑定及 reservation/before_send；`research_role_transport.py` receipt_state、fresh/历史 paid边界及定向权限测试。 |
| root | worker identity/send分离、round dispatched恢复、写路径签发调用、公共状态/必要真实撤回接点。 |
| C | 仅复无票恢复红；版本core齐后新增唯一正常到期承接验收，保原unknown绿不重。 |

冻结前须一次定下：版本技术周期复用哪一现有常量；可信导入绑定真实project owner的内调用位置；chain原始expired stop与显式user_stop的精确派生规则；receipt_state在metadata同事务内的私核与只读wrapper签名。不能以 broad skip active/except fallback 代替这些判据。不添加通用许可registry、迁移脚本或跨chain承接。

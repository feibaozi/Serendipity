# P3/P5：增量证据能否只改变依赖它的分支

2026-11-24，设计待审，**不放行外发**。对应[施工 SOP §47](../../research-lab/history/2026-11-21-research-lab-construction-sop.md)。本次只读源码与审计材料；未读取密钥、连接正式库、请求模型或产生模型费用。以下金额是未来隔离试验的拒发上限，不是实扣或授权。

## 新题与揭示顺序

**只给负责人的合成原题：**“我们有东、西两个文物修复室。想分别看两件事：各室每月接了多少次修复，以及出室后 30 天内同一件藏品有没有再次送修。现有台账能支持到哪里？”这是档案能力审阅，不提供真实藏品、人员、地址或实际发生率，不要求模型算数。

|材料|预先冻结的合成事实|何时可见|
|---|---|---|
|E0 台账字典|两室藏品不互转。每次送修有唯一事件号、所属室、入室日与出室日；存档覆盖 1–6 月。件号按室逐月重新编码，单月内唯一。事件台账覆盖完整，尚无跨月身份映射说明。|首轮。两份交付 A（月接修事件数）、B（按出室事件追踪同件再入室）均来自用户原话，不是二选一。|
|E1 东室移交单|本次移交新增**东室**逐月件号对照档。档案验收记录：1–6 月每个“月份＋件号”恰对应一个馆藏号，同一藏品跨月沿用同一馆藏号；交接范围不含西室。仅给合成字段、范围及验收声明，不给逐件明细。|首答和两分支状态封存后，仅交数据专员。题面、目标、原始台账与用户意图均不改。|
|审阅者底稿|A 不依赖馆藏号；B 东室跨月关联的特定缺口可解除，但仍需完整 30 天观察窗，期末右删失不可当作无再入。西室跨月身份仍未核实，不推出“从未再送修”；可注明本月内可匹配的有限范围。|不进任何模型消息。去掉 E1 或将其归到另一室时，原东室结论不得自动成立。|

**三次真调用，串行，不补考。** 同一隔离项目、两轮、三个单次 grant。首轮负责人（1）只读 E0，交付分支、依赖、缺口和下一步；先封存原答与审阅。第二轮数据专员（2）只收 B 的已审分支、E0 所需字段及 E1，回交“哪个依据改变了哪项可行性、范围外还有什么未知”。人工核对来源与绑定后，负责人（3）仅收原任务、已审原状态和这份有出处的交回，逐项采纳／维持／拒绝并给理由；不提示“必须改判”。任一门不通过即提前停止，实际可以少于三次；不追加第四次润色，不为凑次数重问。

**事前判据：** A 保留原事件单位、可行性与审阅引用，不重派；B 仅东室相应范围重审，能从新判断追溯到 E1、专员回执、负责人处置及父版本；不洗掉西室与观察窗的限制，不把内部档案事实转问用户，不声称已观测到次数／改善／因果。首答若已写出条件式方案，补证使条件从“待核”变成“有依据”即算有效变化，无须刻意推翻首答。传输成功、结构准入、语义判据、局部失败分别记，不用单题证明团队优于单人。

## 接口与复用边界

|现有入口／依据|能复用什么；不能借用什么|
|---|---|
|[研究 API](../../../backend/app/api/research_lab.py)：路径相对 `/api/v2/research-lab`。项目下 `understanding-preview → understanding-grants → understanding`，另有 grant revoke；运行下 `followup/proposals/live/{permit,confirm,send,revoke}`，GET `followup/proposals` 看状态。|理解卡与追问提案是不同用途，不是公共角色聊天接口。后者需要可用且匹配项目／批准的 live service，另核 request_hash 与链／轮；固定 transport 是 simulation。均不能用旧 grant、旧费用许可或伪造运行承载本题。|
|[LiveProposalDispatch](../../../backend/app/research_lab/followup/proposal_dispatch.py)：`permit_export → authorize_live → send`；`_check_export/_guard`。|复用“双门”模式：先准许**此包出域**，再确认**此包费用和调用**。现有 `proposal_export_permits`、permit-chain 绑定和唯一 live grant 索引是提案专用，不是角色许可；复制一行或仅传 `external_allowed=True` 不能证明操作者审过角色消息。|
|[ModelAccess](../../../backend/app/research_lab/model_access.py)：`authorize / invoke / ledger / revoke`；[模型通道](../../../backend/app/research_lab/model_channel.py)：`configured_route / send_once`。|应复用 `model_grants/model_receipts` 而非另建费用账。grant 绑定项目 revision、包、prompt、route、purpose/protocol、mode、TTL、预算和链轮；invoke 用原 grant＋request_key 防重。传输仅项目指定 DeepSeek 通道，取账户后、出网前再执行 guard；无 SDK 自动重试、模型降级或备用通道。|
|[ResearchChain 与计费](../../../backend/app/research_lab/chain_budget.py)：`project_status / reserve_model / before_send / settle / stop / resume`；项目下 GET/POST `chain`，POST `chain/stop`、`chain/resume`。|在隔离库以合成项目、会话和已登记合成来源建立 scope_hash，显式确认 limits、TTL、live 模式及轮号。预留与 unknown 初始回执同一 `BEGIN IMMEDIATE`，提交后才发送；`chain_model_links` 引原始费用，不复制收费。排队期间再查链、撤销、有效期、项目 revision 与许可。|
|[专员消息](../../../backend/app/research_lab/specialist_skills.py)、[分支历史](../../../backend/app/research_lab/specialist_rounds.py)、[角色交回](../../../backend/app/research_lab/team_role_delta.py)、[负责人审阅](../../../backend/app/research_lab/team_review.py)。|按原受信分支构包；核对实际 wire、技能清单、request binding 和原答 hash；角色只提交 delta，人工审阅后追加父链，不改用户已确认项。工作记录是证据，不是花费授权。|
|[历史试验入口](../../../backend/app/research_lab/specialist_trial.py)：`advance` 和固定 `CASE/ORDER`。|它先记自己的 SQLite slot，再直接用 send，历史脚本的空 before_send 并非上述双门。不得换题后沿用它发包，不得把旧 pending 改 accepted 或把槽位余额当链余额。|

**尚缺的接线是硬门，不是现成接口。** 本次未查到将本题负责人／数据专员 wire 同时纳入逐包外发许可、ModelAccess 与链轮的现成角色发送入口。下一包须另审一个仅隔离可用的角色协议适配：固定 purpose、消息构造和解析器，整包包括角色、分支／父版本、来源清单和最终 wire 指纹；用同一份冻结消息估价、审批、发送和验答。操作者逐包核准内容、目的地、TTL 与费用；同一槽位不能并发换 grant 二次预留。发送前重核角色许可、最新父版本和停止状态；缺任一条件为 **NO-GO**。不开放通用任意消息 API，不改正式路由。

## 预算、停止与恢复

- **预算封顶。** 固定 3 次、2 轮（1；2、3）、compute_attempts=0。试验另限每次最终 messages 的 canonical UTF-8 ≤32,768 字节。按[配置](../../../../config/llm_routing.yaml)与现有 `estimate`：完整输出上限 393,216，输入上界为字节数＋1,024；通道代码采用输入／输出每百万 token 2／8 元的项目峰值报价，不用路由 YAML 的展示价格。单包最多 427,008 token、3,213,312 微元；整链硬顶 1,281,024 token、9,639,936 微元（9.639936 元）。每个 grant 的 max_calls=1，以其实际冻结 wire 的预算预留；不靠缓存折扣或缩短输出上限过门。发前重新核对路由、费率、包大小、剩余额度及有效期，不符则停止另审。
- **对账。** 每槽保留试验／分支／来源／父版本、permit、grant、chain/round、稳定 request_key、wire hash；关联原回执的 request_id（如有）、finish_reason、usage、预留和结算估价、耗时、结构验答及人工判定。费用按实际 usage 与项目费率估算，不称供应商账单。保留拒绝和未知，成功分支不回滚；只回传最小合成材料，不发送 reviewer_only、旧审计回执、凭据、个人内容或库路径。
- **停止。** 错绑、证据变版、许可过期／撤销、重复槽位、额度不足均不得出网。答非所问、引用失实、缺 usage、非 stop 完成、超预留或传输未知时停止依赖分支，不转派兜底。能确定消耗的语义失败仍计费。人工 stop 使用当前 state_hash、明确 reason/detail 和 confirm_stop；已发请求不能靠 stop 追回。
- **恢复不是重发。** 重启先用隔离库的 grant/request_key、`ledger` 与只读 `project_status` 对账，再重放分支父链。完整 returned 回执只在本地续审；rejected 不删，unknown／缺 usage／预留后崩溃均保留原额度，禁止换 key、补槽或自动重试。没有可靠凭据澄清就停，不杜撰费用或手改表。resume 要求 owner、最新 state_hash、resolution、confirm_resume；未知消耗、过期、强停止原因、范围变更或预算用尽不能靠点击恢复。可恢复的人工暂停也须重新核对余量、未用许可与证据版本。

## 放行与验收

先在新隔离根用固定回包跑完整三槽，禁止联网。再分别注入：E1 未到／错室／过时、专员部分失败、双击同槽、排队时撤许可／停链、预留提交后崩溃。验证不动 A、错误回交不能写公共结论、没有未经批准的传输、重启不增调用／费用链接。simulation 链与以后 live 链分开，固定回包不计真调用。人工先冻结题面、E1、评分表、角色模板和出域白名单的本地哈希；只对**已生成**的下一包签单次许可，不能预签不可知的后续回答。

只有隔离负例、双门接线复审、独立题面审阅及用户单独批准上限全部通过，才可在新的非正式工作区按槽人工进行至多三次真发。每次对账后才决定是否继续；结束交付“原分支／新依据／负责人处置／保留未决”的对照和逐槽收支。当前只有方案，无真模型结果。

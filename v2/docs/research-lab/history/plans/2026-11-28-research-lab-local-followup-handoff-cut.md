# 保存后本地复审的公共记录与负责人交接

2026-11-28。实际入口探针已到登记→补料→本地专员及负责人返回，主研究记录原先没有引用这些回件。**§6 合同已实现；领域、权限、正常服务入口和前端固定响应验收已通过，详见施工历史 §55.103。真正保存后自主研究及第二有效汇总仍未完成。** 承接[主 SOP](2026-11-27-research-lab-collaboration-sop.md)、[summary owner](2026-11-27-research-lab-summary-owner-cut.md)及历史 §55.101。

## 1. 真实边界

首探针受低层 synthetic dataset 无受控预览前置阻断，不是补料交接产品红。保持原 Parquet 字节，经正常 registration-preview/confirm 得到规范 dataset 身份后，POST inbox及两份本地回件成立。注册身份/context不同，未回写旧项目或旧票。原 registered pytest 因观察 claimed 瞬态过早退出；原场只读确认和额外完整复验分别计证，不把它们混成原场恢复。

回件始终 external_allowed=False、authorized_to_execute=False；原已保存 summary/evidence/round/notebook/owner及完成job不变。此时不能仅删 stale 或 _saved 门，也不能把 local callback 改名 ModelAccess owner。callback 返回与真实研究自主是两种证据。

## 2. 长期分层及本片行为

采用“来源原件→公共交接记录→实际执行者按权限消费”的分层。公共交接记录是长期来源层，不是临时第二研究队列；不设新的 claim、轮次或模型重试循环。后续有权的实际研究执行者仍须产生自己的真实回件/application，不能把来源记录当其决定。

本片在现有 inbox 维护中，把已返回的本地专员、负责人及已授权后继回件绑定到同一公共研究记录，正常GET只读展示。副本只保存原件指针、冻结许可和出处；正文从实际原件按本地权限读取。初始 summary 和主任务 work 不覆写、不伪造新work或新summary；展示清楚“本地局部复审、尚未纳入有效汇总”。缺执行器据实显示能力状态，不冒充用户未授权。

本地处理、已明确在原许可内的投影、真正需要新增材料许可必须区分。本片**只处理 local_only 来源**，不自动产生后两种许可，也不因为已有本地回件就制造向用户申请外发的问题。角色实际提出有用途的共享需求后，才审具体投影及原件范围；无材料扩展就不问用户。

这层先完成持续维护公共文档的缺口，不能计为“保存后自主新研究/第二有效summary”已完成。后者还须实际角色选择、来源许可、当前事实和业务应用。完整目标不缩成展示记录通过。

## 3. 待冻结接口

新增具体域 `team_followup_handoff.py`，复用 specialist_rounds，不新建队列表或registry：

```text
reconcile(root) -> 是否追加了公共记录
view(root,project,version) -> 本地可读的交接记录列表（只读）
require_handoff(root,project,version,binding) -> 确切历史记录与实际来源
```

稳定身份按 project/version/wake 确定；实际返回回件集合变化时追加新capture，parent和旧capture保留，精确重复零写。只有实际已返回阶段才产生完成原件，不把 pending/claimed 写成 returned。未完成阶段仍由原 inbox 记录管理。

capture 至少保存 project/version、wake、原summary receipt、原disposition binding、task/prior_work/resume、ref/value_hash、实际specialist/lead及可选successor/challenge receipt指针、原许可（本地review/lead/后继/挑战同意及外发/执行False）。不复制补料全文到新authority字段，不把实际ModelAccess原点写成local或反过来。

独立验证必须读取真实 inbox binding/owner/consent、原 saved summary 按receipt的历史原件、实际 disposition/gates、branch_resume/consume与原work及content hash、实际 typed followup/lead回件和引用关系、明确已授权后继的原件链。不能仅相信capture blob/hash或同角色名。历史查询不经只认最新summary的 inbox.status；新summary出现不应使旧交接原件消失。当前性与历史性分开，过时来源可见但不能授权新行动。

闭环维护沿现worker/inbox维护入口，补上“回件提交后记录未同步”的重启接回；不为 returned 回件再调用callback、不为同步创建新模型grant。项目关闭、真实版本变化保原件，不静默重绑旧chain。GET不写、不新领取。

## 4. 权限与前端

正常团队GET及负责人工作区展示实际来源、原任务、专员局部意见、负责人本地处置及权限边界。使用现补料组件，避免再造一套研究菜单或反复显示同一份结论。状态从实际出处派生，不创造“待用户批准”状态来掩盖未安装本地执行器。

任何补料值、reason、target、prior_summary及其转述、wake/hash/receipt等关联metadata，都不因本片进入DeepSeek scope。既有 context/prepare root 及正常模型packet保持原状；新本地记录不进入summary facts或角色materials。确需共享时另走精确来源/值/版本的实际许可，不能靠缩refs或research_allowed推导外发权。

正式计算和用户结项规则完全不变。本片不生成新正式计划、不使用旧批准覆盖新来源。已有冻结计划的有效性须沿实际候选/epoch/hash检查，不因公共展示就代角色改变研究范围。

## 5. 施工与验收

先在已授权源边界内取“本地回件已返回、公共研究记录缺交接”的新红。B单写新域与必要纯来源getter，A独立权限/防外发及历史原件复核，root接worker/正常GET/UI，C负责正常登记后单次入队的新增衔接验收；跨文件先冻实际结构，不并写。

正例核真实本地双回件自动登记/正常GET及工作区引用、原summary/work/job不被替换、重复通知零callback/零模型发送、GET零写；重启只补公共记录；反例核错task/summary/receipt/content或伪同意、未完成回件、历史来源不因最新summary状态被丢弃、禁止外发。需要渲染的前端新区域做定向浏览器验证。

原成功主链不重跑充数；必要新前置使用同一合成文件与原E题，工程登记、callback、观察条件修正和额外重复的开销均单列。真实LLM自主、第二有效summary及正式同题交付分别列待验，不计本片完成。

## 6. 首片具体合同与单写（2026-11-28，冻结施工）

探针现已取得真实最远步骤：canonical登记后同题E主链三固定票完成，正常inbox POST及本地data/lead两回件returned；原summary/evidence/round/notebook/job和owner未变、无回件引用。不能称旧低层synthetic项目被原地修复。工程原观察条件误把claimed当终态已明确，原场只读与额外完整复验分别记账。详见下一施工历史回执。

B单写新domain `team_followup_handoff.py`，接口固定：

```text
reconcile(root) -> bool                 # 现有维护入口调用，无新执行队列
view(root,project,version) -> list[DTO]  # 严格只读
require_handoff(root,project,version,binding) -> 实际row＋已核原件
```

使用既有 review journal 的 specialist_rounds，subject明确为本地handoff，不成为普通角色material source。每个wake稳定身份，source实际完成回件集合变化时追加capture；完全相同source/consent幂等零写。至少specialist已returned才形成完成交接；不把ready/claimed当returned。没有完成原件的pending仍由既有inbox管理，本片不新造claim控制。

capture event包含op/local身份、project/version/wake、原summary/disposition/task/prior_work/resume/ref/value_hash、specialist/lead和可选实际后继完成票与receipt、原冻结consent；不复制本地全文、不接受caller reply blob、不写ModelAccess producer。仅原allow_local_lead/后继/挑战许可涵盖的真实回件可纳入。source当前阶段从实际返回原件派生，不能单信wakes.state。部分完成可追加后续原件，旧行不覆盖。

require_handoff必须沿实际wakes.binding/seal/owner及冻结许可，按原review version定位原journal并查原summary receipt、disposition/gates、branch_resume/消费/原work/ref/hash/recheck、实际typed local Review/LeadReview及原ticket/步骤链、lead.specialist_receipt精确关联。显式已授权后继如有则逐原件；未授权不得收。不得通过actions._current/current inbox.status/current _capacity验证历史，也不能信caller packet/hash。历史来源缺损应可诊断、不能用最新状态补齐或藏为不存在。

DTO固定公开本地属性：binding/稳定handoff_id、project_id/review_version/wake/summary_receipt/task_id/role、source_kind='local_followup'、permission={local_only:true,external_allowed:false,authorized_to_execute:false}、specialist和可选lead/后继实际处置及其receipt、source_current、effective_summary=false。正文只按本地权限从原typed回件读取，不给外部模型。source_current与历史可见性分开；新summary或链撤回不使旧原件消失。不制造needs_permission提问；未安装executor不得标成用户拒绝。

root在既有worker维护中调用reconcile，故回件提交后同步前的重启可只补记录，不重调callback、不建新模型票。reconcile必须遵守项目关闭屏障：closed不新写主成果/journal；已登记历史只读照看。按真实项目/version/原consent处理，某条损坏不拖停独立记录。GET只view，不触reconcile。

root将DTO接入正常团队GET/同题负责人公共工作区，明确‘局部复审尚未并入当前汇总’，沿现补料组件避免重复独立研究菜单。新handoff不进入context/prepare、summary facts、role材料、dispatch work或ModelAccess packet，不改变原summary receipt/模型scope，不重开completed job冒研究续办。

A单写新增权限/原件/防外发测试并审核B来源校验；C单写正常入口新衔接测试（用真实登记前置），root单写worker/round/HTTP/UI整合与文档。实际DTO内部更细字段先消息对齐，不并写文件。新红必须实际本地双回件已到而公共交接尚缺，原成功主链不重跑当新证据；可复用持久源场只验新增reconcile/GET。

本片完成判据仅是本地权限内真实回件能自动进公共研究记录、历史可核/重复零副作用/不扩大外发，**不是**第二有效summary或真实自主研究完成。真正后继研究仍须负责人实际选择、可执行能力和来源许可；这些是后续独立能力，不替换本层、不临时丢弃来源层。六包总目标和正式计算/用户结项关口保持。

# 负责人持续步骤：已知拒件回本人

2026-11-27。状态：**已实现，十个新增域、六个新增运输、十三票正常服务链及新补正票两项恢复已通过；no_progress新事实重入及其它stage未接**。证据见[施工历史§55.76–79](../2026-11-21-research-lab-construction-sop.md)。红session41711 exit1、15.81秒，七唯一returned，root只读原库确认rejected/receipt=None/pending空；原始union错误混入其它动作噪声。现场根_tmp/sop-owner-step-rejection-test/red。本片只修新owner工作步骤的通用接续，不改研究答案或旧封存。承接[owner-stage ADR §8](2026-11-27-research-lab-owner-stage-work-cut.md#8-首协调切片的具体合同与文件归属)。

## 1. 断点与施工顺序

当前team_owner_work已接进度、真实协助和原coordination业务应用。实际代码中，rejected结果保存raw与safe_errors、receipt=None；pending不领取rejected，prepare父绑定还从receipt.result_binding取值。因此不能仅把rejected加入pending：还必须保真实known结果身份、父链、安全拒因和paid证明。unknown仍是claimed，必须核原票，不能生成补正。

先由C通过正常应用生命周期/入队取新红，保存七张returned和原业务Hold。红后冻结本合同，B改owner域，A改运输证明，root改必要运行时及合同版本，C只升级此新正常夹具。原十二票正常链和六恢复已成功，不重跑。域/运输新增断言先红后绿，主代理通过一次正常入口验收后再补其新增恢复点。若实际红与代码判断不同，先查明，不按候选方案盲改。

## 2. 同一journal的结果与补正合同

不加新rejection family/队列/DB/任务类型。owner_work_id和stage_origin不变。每步公开域记录增加result_binding：claimed=None；accepted/rejected/no_progress均是其真实result行binding。accepted八键receipt保持现精确结构，receipt.result_binding必须等于该步result_binding。parent_step_binding统一绑定上一known result，不能从可能为空的receipt取值。

packet必需repair_context，首次或上一步accepted为None；上一步已知rejected为：

```text
{step_binding, result_binding, safe_errors}
```

内容只从确切已保存拒件推导。拒件原raw本地保存，不放进repair_context或其它wire字段。input_origins增加`{kind:'owner_rejection',owner_work_id,step_binding,result_binding}`，只准status=rejected，且与repair_context/parent_step_binding同指本owner立即前一known result；不挑较早拒件、不跨题。继承该步骤的完整真实materials/source_versions，而不是它引用的子集；更早拒件由此原packet递归保来源，不另挑旧拒件。历史require_input_scope按步骤前缀重建，不能把未来消息混入旧packet；repair_context参与context_binding和packet binding。claimed/unknown即使新增消息仍复用原packet，不能生成补正兄弟票。下一步仍允许现有progress、ask、business三动作，提供安全拒因和当前真实schema，不替角色改答或要求照抄某个结果。

require_result保持accepted-only。新增只读require_known_result(db,version,owner_work_id,step_binding)，返回精确六字段：`packet,status,raw,producer,result_binding,safe_errors`，accepted时safe_errors显式None。只接受已保存且status属于accepted/rejected/no_progress的result；claimed/unknown拒绝，核producer/原ticket与该result对应。供运输读取known拒件，不伪造成功receipt/application。纠正后上步accepted时repair_context=None，但历史完整scope仍由真实owner_step/owner_rejection祖先保留，不能丢弃曾读宽源。

## 3. 安全错误与无进展

safe_errors只含可信字段路径、固定规则和必要schema合法选项，不含异常原文/坏值。union错误按实际唯一顶层动作归并，坏progress明确到task_progress.next_action，不能混入另外两个动作的缺字段噪声。业务守卫错误只给固定规则，权限不因返修放宽。

重复拒件比较客观错误和有效结构，忽略summary/approach/reason换词、非法随机值、claim/parent/head绑定变化。保留合法角色/refs/等待对象/依赖/动作结构，以及完整材料及版本、实际相关任务成果/新协助消息。对相同客观问题且真实事实未变的重复拒件进入no_progress，不再自动领取；不存在固定次数/token/费用限制。真实结构纠正可继续，负责人可自行选择求助或不同有效动作。

当前本片不把no_progress的head/hash变化当新进展，也不自动无限再次唤醒。进入no_progress后基于实际新增证据恢复、负责人阶段改派/收窄/退出等后续机制需要单独真实断点验收；未接不得宣称已解决。已接的是known rejected回本人及纠正后的正常协作，不是所有无进展情况的自主裁决。

## 4. 发送、事务与运行时

运输收到owner_rejection来源时先读取原known result，再重建原packet/wire，从原票读取actualpaid raw及producer wire_hash并比对；原scope继续独立重建。拒件只本地入库而没有实际paid，不能授权新发送。历史读取使用current=False，真正新发送仍校当前project/version/权限/原coordination阶段条件。旧阶段已被取代或材料许可变化不得自动续发。

同事务沿现模式：解析/校当前条件→暂存accepted result→实际应用→owner application，不新增received中间事件。业务ValueError等拒收回滚tentative分支和半份应用后保存独立rejected result；RuntimeError等技术中断整体回滚，ModelAccess仍保actualpaid原答，运输原票可对账。重复同票同raw/producer只读复用；同票冲突拒绝。已发unknown不进入repair_context，不换号/换票重发。

worker复用pending/futures/wake，已知rejected可准备新步骤，no_progress保持明确停止状态；准备失败不得被称为未知运输。新packet合同更新当前TEAM_CONTRACT_VERSION，旧运行票据保留，只读历史不回写，无兼容分支/migration。

## 5. 单写分工与验收

- B：team_owner_work.py及新增域测试；结果binding、repair_context、scope、safe_errors、重复拒件无进展、事务与原件保留。
- A：research_role_transport.py及新增运输测试；owner_rejection实际paid证明/伪本地拒件与unknown拒绝/原scope闭包，不动普通成功矩阵。
- C：test_team_owner_step_rejection_api.py；先保红，冻结后升级为坏progress→本人安全补正→原正常协作与summary，测试决策全固定，不能记真实自主。
- root：本合同/历史/交接页、research_team_round.py合同版本、必要worker状态及唯一正常合验。共享文件不并写。

验收须核七票拒件现场保留、同owner身份有新的paid补正步骤、wire无坏raw/坏值、原coordination坏答/Hold/相关method与独立成果不变。纠正结果实际应用一次，后续真实helper/业务/summary来源paid证明完整；没有人工补反馈/代改答/模拟用户授权。域另验换词/非法随机值不空转、仍rejected期间真实新事实与合法结构差异可区分（不等于no_progress自动重入）、unknown零新补正、伪本地拒件零发送、技术回滚。恢复单独补新补正票paid-before-intake与unknown，不能用旧正常六例替代。

真实DeepSeek/token/费用及正式研究计算新增零；仅同进程故障则如此记录，不冒充真实重启。其它四stage、owner工具、helper自身返修/停滞、no_progress实际新证据重入与完整同题用户计算闭环继续未完成。

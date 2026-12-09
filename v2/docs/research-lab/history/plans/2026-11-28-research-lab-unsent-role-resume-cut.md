# 已派工但未首发的角色接回

2026-11-28。承接历史55.145及C本轮两个独立固定供应方场。原78318过期场与九张returned保留。

## 真实断点

round.begin(resume_existing=True)对dispatched只接known非None；已dispatch但根本没有运输记录的原packet因此无人首发。新有效授权fixture已精准红，另实际unknown原票零重发已绿。工程unknown来自明示供应方故障，不算自然自主。

## 冻结最小合同

Provider.role_unattempted(role,ticket,packet)为明确只读谓词。先核actual dispatch原packet/同role/task_ticket/wire/version，再核持久运输账。任何该logicalticket的chain link或model receipt（包括unknown/rejected/returned/inflight）都不能当未发；不一致原件拒。仅无发送原件时True。unused grant本身不等于已发送，须依现ModelAccess提交reservation/receipt后才发送的不变量核，旧grant不改。所有账户共享的完整账记录都参与，不按当前一个账号判断。函数不reserve/send/变任务状态。

root在正常resume入口继续先接原known回件。known=None且明确role_unattempted=True时，将原packet按现四槽执行provider.role首次发送，仍同ticket/同任务，不改ready、不另造任务。发送前现许可、材料、角色/当前等待图和ModelAccess原子防重复守卫照常核，readonly判断不是发送授权。已发unknown继续原票对账，不排兄弟票。缺必要新Provider能力应明确暴露接口缺失，不给旧测试替身fallback。

## 单写及验收

A独占transport谓词和新必要权限测试。root独占round恢复排队。C独占本次新正常测试及报告。先仅复未过首发node至同原packet实际首发/交件，原unknown成功场通过新增谓词/原入口只读或零发送尾验，不重建其原供应方故障。三个账与原packet/raw/未知状态前后核同。

续授权为另一个通用缺口，本修不改链TTL、scope或正式计算门。旧过期原场待可追溯授权版本正常接回，不另造新case躲到期。测试仅固定工程验证。

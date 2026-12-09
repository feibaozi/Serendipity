# 纯题意协助：保真实引用，不把意图当观测

2026-11-27。状态：**最小修正已实施，三个新增领域节点及一个实际运输节点通过（固定供应方）**。承接[lead-owner bootstrap](2026-11-27-research-lab-lead-owner-bootstrap-cut.md)。首阶段正常六票及新增六恢复已各有通过回执；本片不重它们，只修已经公布的_question引用在实际登记时被误拒。详见施工历史 §55.92–93。

## 1. 实证与根因

C新增test_team_question_intent_assistance.py::test_lead_can_ask_a_real_idle_helper_about_only_the_question_intent。有效保留红2.97秒：真实原题/空非Question材料bootstrap，owner合法AskRole refs=['_question']，known rejected/安全owner_stage_contract，零helper/work/primary，phase preparing、first_reply=None，原问及源版本不变。现场根_tmp/sop-question-intent-assistance-test/red-valid。此前同断点未commit的3.24秒只属夹具未保现场，另父目录不存在不是产品红。

_register当前把完整父材料中的_question删去再要求refs非空。Question已是实际root材料并在owner wire enum中合法公布，执行却误拒。不是缺数据，应允许对真实用户意图求助，不填假dataset满足数量。

## 2. 最小通用修正

C单写team_consultation._register，将真实assistance refs从sorted(set(materials)-{'_question'})改为sorted(materials)，保完整真实父输入，不按AskRole.refs洗窄，也不增加Question专用fallback。保原空scope拒收/值版本/原owner Ask paid来源/真实helper身份/原角色回信完整规则。已有ask/assignment/票据由原journal读，不回写或重新登记。

Question作为intent而非observation；peer:<rid>的实际引用根递归仍为intent，不能从合法PeerAnswer洗成数值观测。复用现evidence_roots/dispatch.require_observation_basis判据，不新增数据来源/配置/任意执行算子。AskRole.schema本来允许_question，属于执行缺口修复，无新外发材料或模型动作；不以新TEAM版本让旧票重发。

## 3. 验收及边界

先只复验本未过域节点：实际登记、领取、合法PeerAnswer交回同owner；source仅真实Question、版本未变、无delivery/primary/正式计算、无fake材料。新增反例以Question直接或纯intent peer为DataReply observed依据均拒，保持来源链。必要独立运输新增点仅验实际Question-only Ask/PeerAnswer的ModelAccess原票和wire/source资格，不重旧正常矩阵。

已成功helper票/旧原件不动，unknown仍原票对账。root当前worker两恢复修正与纯题意登记文件单写分离；任何在途恢复/真进程kill验收期间不改生产。A同版本/跨contract初始防重审计独立推进，不能为单行修正迁写旧producer。

此片仍固定供应方/合成材料工程验证；不能代用户确认意图，也不让clarification回信变用户批准。正式计算/结项权限不变，关键用户意图仍须集中提问。真实自主研究、其它owner阶段各按实际证据分别报告；首 owner 返回尚未收件时的实际进程重启另见历史 §55.92，不泛化到所有阶段。

实际运输节点 test_team_question_intent_paid_transport.py::test_paid_question_only_helper_returns_intent_without_becoming_observation，1passed5.68秒。三张真实持久 returned 票对应 owner Ask→observer 回信→同 owner business/publication；供应方固定，真实外部调用零。请求与回信 refs 仅 _question，而完整父输入仍有 dataset＋_question，不称纯 Question 项目运输。Question、纯题意 peer、dataset 混合题意 peer 三种 observed 交件均拒且不留 work；题意不会因完整输入含 dataset 洗成观测。根 _tmp/sop-question-intent-paid-bridge；未发 data/summary，不算完整研究闭环。

# 研究实验室

当前实验室运行路线为单 Agent；多 Agent 系统已封存。当前单 Agent 权限、审批和计算边界见下列现行 SOP，QDC 业务库施工状态见[QDC 施工记录](../qdc-platform-database-construction-progress.md)。

| 用途 | 文档 |
|---|---|
| 当前单 Agent 执行边界 | [审批与计算 SOP](single-agent/approval-compute-sop.md) · [单 Agent 首轮验收记录](single-agent/approval-compute-progress.md) |
| 当前单 Agent 设计 | [实验室主方案](2026-11-05-agent-research-lab-plan.md) · [审批与计算 SOP](single-agent/approval-compute-sop.md) |
| 已封存的多 Agent 工程 | [历史协作设计](round-design.md) · [历史角色决策手册](2026-11-25-research-decision-handbook-v1.md) · [历史施工 SOP](round-sop.md) · [实现审计](round-audit.md) · [逐文件核对清册](round-doc-inventory.md) |
| 查看原题 | [原六案索引](cases/2026-11-21-research-case-delivery-index.md) · [D 的原案例范围](cases/2026-11-21-research-case-delivery-index.md) |
| 核实已验能力 | [外层生命周期阶段报告](history/plans/2026-11-30-research-lab-outer-lifecycle-report.md) · [逐项证据矩阵](history/plans/2026-11-30-research-lab-outer-lifecycle-acceptance.md) |
| 追溯旧决定或失败现场 | [按章节查施工历史](history/2026-11-21-research-lab-construction-sop.md) · [主方案修订历史](history/2026-11-05-agent-research-lab-plan-history.md) · [协作审核](history/2026-11-27-research-lab-collaboration-audit.md) |

新阶段 SOP、提示词和交接材料归入本目录。历史文档保留有独立价值的决策、试验结果、失败现场及仍被引用的来源。已替代的启动指令可在核对引用后删除。旧切片设计按具体问题从所属阶段 SOP 或施工历史追查。

## 目录与保留规则

- 本目录：当前 SOP、提示词、主方案与研究职责。
- `cases/`：原六案题面与交付索引。
- [history/](history/README.md)：施工历史、设计修订和旧阶段方案；仅供追溯，不作为当前启动指令。
- 审计证据继续留在 `../audits/`，授权凭证留在 `../evidence/`；保持封存材料、原回件及发送记录原样。

不要求永久保留所有旧文档。重复启动提示词、无独立结论的草稿和一次性中间文件可在核对引用后删除；独有决定、授权边界、验收结论、失败现场及其来源保留。后续新增临时文件统一放项目根 `_tmp/`，不要写入文档区。

### 日常只读什么

单 Agent 运行边界以[审批与计算 SOP](single-agent/approval-compute-sop.md)和[当前产品设计](2026-11-05-agent-research-lab-plan.md)为准；QDC 数据口径以[数据库主设计](../2026-12-05-qdc-platform-data-design.md)和[业务库施工 SOP](../plans/2026-12-08-qdc-platform-database-construction-sop.md)为准。历史多 Agent 设计和旧阶段验收不加入默认上下文，只在当前问题需要时定向追查，避免旧指令混入当前工作。

### 哪些旧材料可以删除

| 材料 | 处理方式 |
|---|---|
| 已被替代的 `/goal` 提示词、重复导出、空草稿 | 核对引用并保留删除清单中的原路径、指纹和原因后删除，不另存一份全文备份。 |
| 旧 SOP、切片设计 | 有独有决定、失败原因或判据的归档；若独有内容已完整纳入施工历史或阶段报告，修正引用后可删除原文，不永久保留每个版本。 |
| 阶段报告、验收矩阵 | 保留支撑当前能力结论的版本；无独立证据的重复摘要可以删除。 |
| 授权、原回件、封存包、持久发送记录及其必要证据 | 保留原件；不能因为旧方案删除而一起删除。 |
| 临时脚本、缓存、中间输出 | 确认没有活动进程使用，也不是唯一复现或证据来源后清理；`_tmp/` 内的原案例工作区和账本不能按临时文件一并删除。 |

审计原件仍在原目录，统一从本入口和历史章节查找：[早期基线](../audits/2026-11-16-research-lab-baseline.md)、[模型访问验收](../audits/2026-11-16-research-lab-model-access.md)、[持续模型授权](../evidence/2026-11-28-research-lab-standing-model-instruction.json)、[阶段授权承接](../evidence/2026-11-28-research-lab-sop-b-model-instruction.json)。这些原件不属于旧文档清理对象。

本次整理迁移 54 份文档，删除 1 份已收口阶段的重复启动提示词；路径映射与删除文件指纹见[整理清单](history/2026-12-01-document-organization.json)。根目录交接页作为稳定入口保留。

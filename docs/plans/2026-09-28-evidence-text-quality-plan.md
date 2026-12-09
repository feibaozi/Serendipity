# Evidence Text Quality Contract Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement the plan task-by-task.

**Goal:** 为证据关系提供明确的文本可用等级，区分正文缺失、摘要可用、仅元数据和非文本证据，避免把来源限制误报为关联失败或系统阻断。

**Architecture:** 不新增表、不修改原始事实。后端在读取关系上下文和图谱时，根据已有 `news_policy_raw_v2`、`raw_evidence_v2` 的字段即时计算文本等级；前端在证据图谱和候选审核中展示该等级。文本质量统计作为只读接口提供，暂不接入评分、LLM、Obsidian 和每日闭环。

**Tech Stack:** FastAPI、SQLite、React、TypeScript、pytest、Vite。

---

### Task 1: 建立文本可用等级读取契约

**Files:**
- Create: `v2/backend/app/evidence/text_quality.py`
- Modify: `v2/backend/app/evidence/repository.py`
- Modify: `v2/backend/app/api/evidence.py`
- Test: `v2/backend/tests/test_evidence_text_quality.py`

**Rules:**
- `full_text`: 对应原文记录存在且 `content` 非空。
- `summary_only`: 没有正文，但存在摘要或证据摘要。
- `metadata_only`: 文本类证据只有标题、日期、来源等元数据。
- `not_applicable`: 行情、资金、海外数值等非文本证据。

**Steps:**
1. 先写四类等级、统计计数和历史截点测试。
2. 实现纯读取分类函数。
3. 在关系上下文和图谱响应中增加 `text_quality`，不返回图谱正文。
4. 新增 `GET /api/v2/evidence/text-quality` 只读统计接口。
5. 运行专项测试和现有证据关系测试。

### Task 2: 接入 React 展示

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/components/admin/EvidenceGraphPanel.tsx`
- Modify: `v2/frontend/src/components/admin/EvidenceReviewPanel.tsx`
- Modify: `v2/frontend/src/styles.css`

**Steps:**
1. 增加文本质量类型和 API 类型。
2. 在关系详情中展示文本等级和正文可引用状态。
3. 只有 `full_text` 展示“查看原文正文”；摘要级证据显示“来源未提供独立正文”。
4. 非文本证据显示“不适用”，不提供原文按钮。
5. 构建前端确认不影响现有审核和图谱切换。

### Task 3: 文档、回归和交付闸门

**Files:**
- Modify: `v2/docs/2026-09-22-news-policy-overseas-obsidian-integration-plan.md`
- Modify: `v2/docs/升级进度.md`

**Checks:**
- 四类文本等级均有自动化测试。
- 历史截点不会读取截点后的证据。
- 正文缺失不改变关系状态，不进入领域级阻断。
- `python -m pytest -q v2/backend/tests`
- `python -m compileall -q v2/backend/app`
- `npm run build`

**Boundary:** 本切片不补采新闻正文、不将摘要复制为正文、不调用 LLM、不写 Obsidian、不接入评分和每日闭环。

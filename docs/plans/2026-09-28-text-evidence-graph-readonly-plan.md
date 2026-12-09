# 文本证据图谱只读查询实施方案

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在不改变评分、信号、每日闭环和原始新闻事实的前提下，提供统一的文本证据图谱只读查询能力。

**Architecture:** 复用 `raw_evidence_v2`、`evidence_relation_v2` 和 `news_policy_raw_v2`。后端按历史截点过滤关系，返回轻量证据节点、关系边和来源摘要；正文仍通过已有关系上下文接口按需读取。前端在“证据审核”旁增加只读“证据图谱”工作区，支持对象、状态和历史截点筛选。

**Tech Stack:** FastAPI、SQLite、React、TypeScript、lucide-react、pytest、Vite。

---

### Task 1: 建立证据图谱查询契约

**Files:**
- Modify: `v2/backend/app/evidence/repository.py`
- Modify: `v2/backend/app/api/evidence.py`
- Test: `v2/backend/tests/test_evidence_graph.py`

**Step 1: Write the failing test**

验证同一证据可以关联多个目标；查询结果包含关系、轻量证据摘要、来源文章摘要；`as_of` 会排除未来有效关系；不返回正文全文。

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_evidence_graph.py -q`

Expected: 因为查询函数和接口尚不存在而失败。

**Step 3: Write minimal implementation**

新增 `list_evidence_graph`，复用既有关系过滤规则，返回 `nodes`、`edges`、`records`、`total_count`、`truncated` 和 `temporal_policy`。关系边只带标题、摘要、来源、时间、URL、可靠性和 `evidence_id`；正文不进入图谱响应。新增 `GET /api/v2/evidence/graph`。

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_evidence_graph.py tests/test_evidence_relation.py -q`

Expected: PASS。

### Task 2: 增加 React 查询客户端和只读图谱面板

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Create: `v2/frontend/src/components/admin/EvidenceGraphPanel.tsx`
- Modify: `v2/frontend/src/features/admin/DataSourcesPanel.tsx`
- Modify: `v2/frontend/src/components/admin/AdminWorkspaceNav.tsx`
- Modify: `v2/frontend/src/hooks/useAdminNavigation.ts`
- Modify: `v2/frontend/src/styles.css`

**Step 1: Write the implementation**

增加图谱响应类型和查询函数。图谱面板提供对象类型、对象 ID、审核状态、历史截点和查询按钮；结果按证据边展示来源、关系、目标、置信度、有效期和摘要，并提供“查看上下文”入口复用已有正文接口。

**Step 2: Run frontend verification**

Run: `npm run build`

Expected: Vite 构建通过；大 chunk warning 不作为失败。

### Task 3: 更新施工记录并进行端到端验证

**Files:**
- Modify: `v2/docs/2026-09-22-news-policy-overseas-obsidian-integration-plan.md`
- Modify: `v2/docs/升级进度.md`

**Step 1: Run focused tests**

Run: `python -m pytest tests/test_evidence_graph.py tests/test_evidence_relation.py tests/test_news_policy.py -q`

**Step 2: Run Python compilation**

Run: `python -m compileall -q app`

**Step 3: Run frontend build**

Run: `npm run build`

**Step 4: Verify the live API**

请求 `/api/v2/evidence/graph?as_of=...`，确认接口返回 200、未来关系为 0、响应中不含正文全文。

**Boundary:** 本切片不新增表、不调用 LLM、不自动确认关系、不写 Obsidian、不接入评分、动作信号、简报或每日闭环。下一阶段再做 Obsidian 原始镜像和知识变更集。

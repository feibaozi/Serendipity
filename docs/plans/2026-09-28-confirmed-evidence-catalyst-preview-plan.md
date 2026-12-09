# Confirmed Evidence Catalyst Preview Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将已确认的证据关系转换为可追溯的催化事件草稿预览，不写入正式催化事件表，也不改变评分、信号和每日闭环。

**Architecture:** 新增证据域只读预览服务，从 `evidence_relation_v2` 读取 `review_status=confirmed` 的关系，再读取现有证据上下文和文本质量。服务输出带 `draft_id`、关系/证据引用、目标对象、事件类型、方向和文本质量的预览记录；候选关系、被拒绝关系和不支持的目标类型只进入排除计数，不参与预览。正式催化事件物化函数保持不变，预览接口不写数据库。

**Tech Stack:** FastAPI、SQLite 现有 V2 repository、React、TypeScript、Vitest/pytest 现有测试工具。

---

### Task 1: 创建证据关系到催化草稿的只读服务

**Files:**
- Create: `v2/backend/app/catalysts/evidence_preview.py`
- Modify: `v2/backend/app/api/evidence.py`
- Test: `v2/backend/tests/test_evidence_catalyst_preview.py`

**Step 1: Write the failing test**

覆盖四项契约：只读取已确认关系；摘要级文本仍可预览但保留 `summary_only`；候选关系被排除；调用前后 `catalyst_event_v2` 行数不变。

**Step 2: Run the focused test to verify it fails**

Run: `python -m pytest tests/test_evidence_catalyst_preview.py -q --basetemp=.tmp/pytest-p42-initial`

Expected: FAIL because the preview service and endpoint do not exist。

**Step 3: Implement the minimal service**

服务只读取现有关系、证据和新闻上下文；利用催化服务已有的确定性事件类型和方向识别；为支持的 `domain/theme/chain_node/stock` 关系输出草稿，为其他目标类型记录排除原因。草稿显式包含 `preview_only=true`、`write_performed=false` 和 `source_policy=confirmed_evidence_relations_only`。

**Step 4: Add the read-only API**

新增 `GET /api/v2/evidence/catalyst-preview`，支持 `target_type`、`target_id`、`as_of`、`limit`，返回状态、统计、草稿和排除项；接口不调用 `persist_catalyst_events`。

**Step 5: Run focused tests**

Run: `python -m pytest tests/test_evidence_catalyst_preview.py -q --basetemp=.tmp/pytest-p42-backend`

Expected: PASS。

### Task 2: 增加前端催化事件预览工作区

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/components/admin/EvidenceWorkspace.tsx`
- Create: `v2/frontend/src/components/admin/EvidenceCatalystPreviewPanel.tsx`
- Modify: `v2/frontend/src/styles.css`

**Step 1: Add typed API client**

声明草稿、排除项和预览响应类型，并封装只读请求。

**Step 2: Add a third evidence workspace tab**

增加“催化事件预览”页签；页面提供对象类型、对象 ID、截至日期和数量筛选，展示明确的“只读预览，未写入正式催化事件”提示。

**Step 3: Render traceable draft cards**

每条草稿展示事件日期、标题、事件类型、方向、目标对象、文本质量、证据关系 ID 和证据 ID；排除项可折叠查看原因。摘要级文本不阻断预览，也不伪造正文。

**Step 4: Build frontend**

Run: `npm run build` in `v2/frontend`

Expected: PASS。

### Task 3: 更新文档并完成回归验证

**Files:**
- Modify: `v2/docs/2026-09-22-news-policy-overseas-obsidian-integration-plan.md`
- Modify: `v2/docs/升级进度.md`

**Step 1: Record P4.2 status**

记录预览接口、只读原则、确认关系门槛和正式物化边界；说明下一阶段再考虑用户确认后的正式物化，不在本任务中自动写入。

**Step 2: Run backend regression**

Run: `python -m pytest tests/test_evidence_catalyst_preview.py tests/test_evidence_text_quality.py tests/test_evidence_graph.py tests/test_evidence_relation.py -q --basetemp=.tmp/pytest-p42-final`

Expected: all focused tests pass。

**Step 3: Verify no formal writes**

调用预览接口前后检查 `catalyst_event_v2` 行数一致，并确认返回 `write_performed=false`。

**Step 4: Clean temporary files**

删除 `.tmp/pytest-p42-*`，不在项目根目录留下临时测试产物。

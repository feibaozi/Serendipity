# Obsidian Source Preview Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement the plan task-by-task.

**Goal:** 为一条已确认证据关系生成稳定、可追溯的 Obsidian 原始资料 Markdown 预览，不直接写入用户 Vault。

**Architecture:** 预览以 `evidence_relation_v2` 的已确认关系为入口，读取现有证据和新闻来源，生成一个唯一 source 页面。数据库仍是事实权威，Obsidian 只接收可读镜像；正文缺失时只输出已保存摘要和明确的文本质量状态，不把摘要伪装成正文。当前切片不需要 Vault 路径、不写文件、不调用 LLM，后续确认后再增加显式导出。

**Tech Stack:** FastAPI、SQLite、React、TypeScript、pytest、Vite。

---

### Task 1: 实现已确认关系的 Source Markdown 生成器

**Files:**
- Create: `v2/backend/app/knowledge/obsidian_source.py`
- Modify: `v2/backend/app/api/evidence.py`
- Test: `v2/backend/tests/test_obsidian_source_preview.py`

**Step 1: Write the failing tests**

覆盖完整正文、摘要级正文缺失、候选关系禁止预览、稳定 `doc_id` 和不写正式表。

**Step 2: Implement the renderer**

用已确认关系上下文生成：唯一 `doc_id`、稳定相对路径、Frontmatter、来源摘要、可确认事实区块、来源与证据区块。输出带 `write_performed=false` 和 `preview_only=true`。

**Step 3: Add read-only API**

新增 `GET /api/v2/evidence/obsidian-source-preview?relation_id=...`。关系不存在、关系未确认、来源事实不存在时返回明确错误；接口不创建目录、不写文件、不修改数据库。

**Step 4: Run focused tests**

Run: `python -m pytest tests/test_obsidian_source_preview.py -q --basetemp=.tmp/pytest-p43-preview`

Expected: PASS。

### Task 2: 增加证据工作区预览入口

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Create: `v2/frontend/src/components/admin/ObsidianSourcePreviewPanel.tsx`
- Modify: `v2/frontend/src/components/admin/EvidenceWorkspace.tsx`
- Modify: `v2/frontend/src/styles.css`

**Step 1: Add typed API client**

声明 Source Markdown 预览响应类型并封装查询。

**Step 2: Add a dedicated tab**

增加“Obsidian 源页预览”页签，只输入已确认关系 ID，展示相对路径、Frontmatter、文本质量和 Markdown 内容。

**Step 3: Keep the boundary visible**

页面明确显示“只读预览、未写入 Vault”，不提供隐式写入按钮；候选关系不能生成预览。

**Step 4: Build frontend**

Run: `npm run build` in `v2/frontend`

Expected: PASS。

### Task 3: Update documentation and regression

**Files:**
- Modify: `v2/docs/2026-09-22-news-policy-overseas-obsidian-integration-plan.md`
- Modify: `v2/docs/升级进度.md`

记录 P4.3 第一切片已完成，说明实际 Vault 写入仍需下一切片显式配置路径并人工验收。

Run:

```powershell
python -m pytest tests/test_obsidian_source_preview.py tests/test_evidence_catalyst_preview.py tests/test_evidence_text_quality.py tests/test_evidence_graph.py tests/test_evidence_relation.py -q --basetemp=.tmp/pytest-p43-final
python -m compileall -q app
cd ..\..\v2\frontend
npm run build
```

Clean `.tmp/pytest-p43-*` after verification.

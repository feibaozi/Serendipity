# P8.10 LLM Review Routing Implementation Plan

> **For Codex:** Execute this plan task by task and keep formal catalyst materialization behind the evidence review ledger.

**Goal:** Add an explicit, auditable LLM candidate-linkage workflow to the evidence workspace without allowing LLM output to enter formal scoring or catalyst materialization directly.

**Architecture:** The user starts one bounded candidate pass for exactly one domain and one observation date. The backend records it as a normal pipeline run using the existing `news_llm_candidate_linkage_update` task, while the task writes only `candidate` evidence relations. The frontend polls that run and then refreshes the existing candidate review queue; confirmation remains the only transition into the formal evidence-driven materialization path.

**Tech Stack:** FastAPI, Pydantic, existing scheduler/task ledger, React, TypeScript, existing evidence review APIs.

---

### Task 1: Add an explicit candidate-linkage trigger contract（已完成）

**Files:**
- Modify: `v2/backend/app/api/news_policy.py`
- Test: `v2/backend/tests/test_news_llm_candidate_api.py`

Add `POST /api/v2/news-policy/llm-candidate-linkage` with `domain_id`, `as_of`, and bounded `limit`. The endpoint creates one existing scheduler run with only `news_llm_candidate_linkage_update`, returns the run, and schedules it in the background. Reject missing/invalid inputs before creating a run.

### Task 2: Add the frontend API contract and polling hook（已完成）

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/components/admin/EvidenceReviewPanel.tsx`

Add a typed request function. In the review panel add compact domain/date/limit controls and one explicit “运行 LLM 候选关联” action. Poll the returned pipeline run through the existing run endpoint, show terminal status/error, and refresh the candidate list when complete.

### Task 3: Keep formal boundaries explicit（已完成）

**Files:**
- Modify: `v2/backend/app/news_policy/llm_candidate_relations.py` only if validation needs tightening
- Modify: `v2/backend/tests/test_news_llm_candidate_relations.py`
- Modify: `v2/backend/tests/test_scheduler.py`

Verify that candidate generation cannot create `confirmed` relations, cannot write catalyst events, is not part of daily closeout, and rejects future/invalid target references. Do not add a fallback that treats candidate relations as confirmed.

### Task 4: Verify and document（已完成）

Run the focused backend tests, the formal-consumer regression suite, Python compilation, and the React production build. Update the P8.10 status in the evidence materialization plan and progress log with the exact verification result.

### 实施结果（2026-09-29）

P8.10 第一切片已完成。新增 `POST /api/v2/news-policy/llm-candidate-linkage`，页面在证据审核工作区提供领域、观察日、新闻上限和单一运行按钮；任务状态通过既有 scheduler run 轮询，终态后自动刷新候选队列与统计。后端仍复用 `news_llm_candidate_linkage_update`，只允许一个领域和一个观察日，候选关系绑定 LLM 任务编号并保持 `llm_proposal` 来源。LLM 结果不能直接确认、不能写入 `catalyst_event_v2`，也未加入每日闭环或分析快照。另将 `relation_propose_v1` 补入统一路由任务白名单、Agnes/DeepSeek/GLM 槽位和优先级配置，避免任务因无可用 slot 被静默回退；同时将其 Prompt/Schema 升级为 v2，明确唯一 `relations` 输出结构，使旧的非契约缓存自动失效，不再把模型成功但结构无效误报成候选。

真实验收：重跑 `solar_pv / 2026-09-28 / 20` 后，18 条候选输入全部完成 LLM 调用，写入 5 条 `llm_proposal` 关系；关系查询接口按 `match_method=llm_proposal` 返回 5 条。4 条不符合严格 Schema 的模型输出被拒绝，任务保持 `partial`，不降级为规则关系。

验证结果：候选接口专项 `2 passed`，LLM 候选关系专项 `4 passed`，调度边界相关测试通过，React/Vite 生产构建通过。构建仅保留既有大 chunk 提示，不影响产物生成。

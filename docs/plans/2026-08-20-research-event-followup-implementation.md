# 研究事件跟踪回流 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将每日简报、研究事件和 T+5/T+10/T+20 复盘连接为一个可追踪的研究闭环。

**Architecture:** 复用 `research_event_v2`、`research_basket_v2` 和 `research_basket_return_v2`，在服务层派生标准周期状态，不新增简报事实表。题材推送以“领域 + 题材 + 事件日 + 来源类型”为幂等身份；已有历史事件先按已保存元数据识别，新事件使用确定性 ID。

**Tech Stack:** FastAPI、SQLite、React、TypeScript、pytest、Vite。

---

### Task 1: 统一研究事件跟踪状态

**Files:**
- Modify: `v2/backend/app/research/service.py`
- Modify: `v2/frontend/src/api/client.ts`
- Test: `v2/backend/tests/test_research.py`

**Step 1:** 为标准周期 T+5/T+10/T+20 派生每周期状态和总体状态：已创建研究、等待结算、部分完成、已完成、数据不足。

**Step 2:** 将派生摘要加入 `list_research_events` 的 `review_summary`，不写入数据库。

**Step 3:** 扩展 TypeScript 类型，供简报和研究页共用。

**Step 4:** 为空收益、进行中、部分结算、完整结算、数据不足补充测试。

### Task 2: 题材推送幂等

**Files:**
- Modify: `v2/backend/app/research/service.py`
- Test: `v2/backend/tests/test_research.py`

**Step 1:** 使用 `domain_id + theme_id + event_date + source_type` 生成幂等键。

**Step 2:** 先识别已有同身份事件；命中时返回原事件和 `already_exists=true`，不重新计算收益、不增加篮子。

**Step 3:** 新事件使用确定性研究事件 ID，并把幂等键写入元数据。

**Step 4:** 验证每日简报重复点击和题材详情重复推送都不会产生重复事实记录。

### Task 3: 简报与研究列表回流

**Files:**
- Modify: `v2/backend/app/research/daily_brief.py`
- Modify: `v2/frontend/src/components/DailyResearchBriefPanel.tsx`
- Modify: `v2/frontend/src/main.tsx`
- Test: `v2/backend/tests/test_daily_research_brief.py`

**Step 1:** 每日简报返回已有研究事件的标准周期摘要。

**Step 2:** 简报顶部题材若已有同日同来源研究事件，按钮改为“查看研究”，不再重复创建。

**Step 3:** 风险与跟踪区域显示研究事件的总体状态和 T+5/T+10/T+20 状态。

### Task 4: 验证与文档

**Files:**
- Modify: `v2/docs/升级方案.md`
- Modify: `v2/docs/升级进度.md`
- Modify: `v2/docs/V2数据层.md`

**Step 1:** 运行研究专项测试和后端全量测试。

**Step 2:** 运行 React production build。

**Step 3:** 更新三份文档，记录不新增表、不自动结算、缺失数据保持显式状态的边界。


# R1.10 研究结论可用性流程实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将已验收的事件级结论可用性规则接入研究摘要、每日简报和研究事件详情，形成可追溯的研究闭环提示。

**Architecture:** 复用现有 `research_review_summary_v1` 只读模型和 `research_conclusion_readiness_v1` 规则。服务端根据事件日决策链及 T+5/T+10/T+20 最新结算事实派生状态、缺口和下一步；前端只展示并跳转到既有证据、收益曲线和结算入口，不新增事实表、不在浏览器重算。

**Tech Stack:** FastAPI、SQLite 只读派生服务、React、TypeScript、Vite、pytest。

---

### Task 1: 扩展事件级研究摘要

**Files:**
- Modify: `v2/backend/app/research/service.py`
- Modify: `v2/frontend/src/api/client.ts`
- Test: `v2/backend/tests/test_research.py`

**Steps:**
1. 从现有事件解释的 `decision_chain` 和统一三周期摘要派生 `conclusion_readiness`。
2. 返回状态、完整证据数、完整结算数、逐周期状态、缺失原因、规则版本和只读政策。
3. 将该字段挂入 `research_review_summary_v1`，保持原字段与收益事实不变。
4. 为完整、部分、无可用结论和未来数据标记补测试。

### Task 2: 接入研究事件详情与每日简报

**Files:**
- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/components/DailyResearchBriefPanel.tsx`
- Modify: `v2/frontend/src/styles.css`

**Steps:**
1. 在事件详情的结论摘要附近展示统一状态、缺口周期和下一步动作。
2. 在每日简报研究事件区域展示同一状态，点击事件进入既有详情。
3. 复用已有事件选择和结算入口，不新增隐式页面状态。
4. 为加载、空数据和部分状态提供清晰展示。

### Task 3: 回归与真实样本验收

**Steps:**
1. 运行研究专项测试和全量后端测试。
2. 运行 TypeScript/Vite 生产构建。
3. 使用 `ai_hardware` 验证 T+5 可用、T+10/T+20 缺口仍明确显示。
4. 确认不写入事实、不使用未来数据、不改变原有收益统计。

### Task 4: 同步进度与数据层契约

**Files:**
- Modify: `v2/docs/升级进度.md`
- Modify: `v2/docs/升级方案.md`
- Modify: `v2/docs/V2数据层.md`

**Steps:**
1. 记录事件级结论状态、日简报回流和跳转入口。
2. 记录当前真实样本不足不构成代码阻断。
3. 保留统计显著性、机器学习调参、自动策略结论为后置项。

# LLM Resilience Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将 LLM 策略拒绝、参数不兼容和普通网络故障分开处理，避免重复发送同一提示词，并让页面显示可理解的降级状态。

**Architecture:** 在任务路由层集中分类供应商错误；策略拒绝和参数不兼容不重复走同一模型及网关回退，普通超时、限流和网络错误仍按现有路由继续尝试。预览助手和领域向导限制对话上下文，提示词明确只做事实整理、风险边界和观察点，不输出交易指令。

**Tech Stack:** Python、SQLite 任务运行记录、pytest、现有 LLM Gateway/Task Router。

---

### Task 1: 固化错误分类契约

**Files:**
- Modify: `Serendipity/core/llm/task_router.py`
- Test: `Serendipity/tests/core/test_llm_resilience.py`

**Steps:**
1. 为策略拒绝、参数不兼容、凭证、限流、超时、网络和供应商错误建立稳定分类码与中文展示名。
2. 为路由结果增加 `error_category`、`fallback_used` 字段，不改变数据库表结构。
3. 扩展任务运行摘要，使历史失败记录能够归入新分类。

### Task 2: 实现非阻断路由行为

**Files:**
- Modify: `Serendipity/core/llm/task_router.py`
- Test: `Serendipity/tests/core/test_llm_resilience.py`

**Steps:**
1. 策略拒绝和参数不兼容不再对同一 slot 重试，也不再进入会重复发送相同提示词的 gateway fallback。
2. 仍允许切换到未尝试的备用 slot；普通网络、超时、限流故障保持现有重试和熔断逻辑。
3. 预览助手只接收脱敏后的错误分类和友好提示，原始错误仅保留在任务记录日志中。

### Task 3: 收紧高风险提示词与上下文长度

**Files:**
- Modify: `Serendipity/core/theme/preview_chat_agent.py`
- Modify: `Serendipity/core/llm/prompts/daily_brief.py`
- Modify: `Serendipity/core/domain/domain_wizard.py`
- Test: `Serendipity/tests/core/test_llm_resilience.py`

**Steps:**
1. 将“操作建议/可执行分析”改为事实解释、风险边界和后续观察点。
2. 只保留最近的有限轮对话，并限制单条消息长度。
3. 保持 YAML/JSON 生成格式不变。

### Task 4: 验证与文档

**Files:**
- Modify: `Serendipity/升级进度.md`
- Modify: `Serendipity/升级方案.md`
- Modify: `Serendipity/V2数据层.md`

**Steps:**
1. 运行 LLM 专项测试、V2 后端全量测试和前端构建。
2. 记录当前 P0 改造范围、用户可见状态和剩余人工验收项。

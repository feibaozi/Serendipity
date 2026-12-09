# V2 LLM Preview Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在 V2 题材详情中提供独立的 LLM 事实解读入口，旧版页面不再是功能验收入口。

**Architecture:** FastAPI 负责根据领域和题材 ID读取当前题材数据、构造有界提示词并调用现有路由审计；React 只负责会话展示、输入状态和错误分类显示。V2 不调用旧版 Streamlit 页面，也不新增评分、研究或行情数据表。

**Tech Stack:** FastAPI、Pydantic、现有 LLM Task Router、React、TypeScript、pytest、Vite。

---

### Task 1: V2 后端预览服务与 API

**Files:**
- Create: `Serendipity/v2/backend/app/llm/__init__.py`
- Create: `Serendipity/v2/backend/app/llm/preview.py`
- Create: `Serendipity/v2/backend/app/api/llm.py`
- Modify: `Serendipity/v2/backend/app/main.py`
- Test: `Serendipity/v2/backend/tests/test_llm_preview.py`

**Steps:**
1. 接收领域、题材、用户问题和有限历史消息。
2. 后端读取题材详情，构造只包含当前页面事实的提示词。
3. 调用现有任务路由，返回模型来源、命中策略、失败分类和友好文案。
4. 策略拒绝、参数不兼容等失败保持 200 响应但返回明确的 <code>ok=false</code> 和分类数据，避免前端将其误判为网络故障。

### Task 2: V2 React 对话面板

**Files:**
- Create: `Serendipity/v2/frontend/src/components/ThemePreviewChatPanel.tsx`
- Modify: `Serendipity/v2/frontend/src/api/client.ts`
- Modify: `Serendipity/v2/frontend/src/main.tsx`
- Modify: `Serendipity/v2/frontend/src/styles.css`

**Steps:**
1. 在题材详情中增加对话面板，支持多轮追问、提交中状态和失败分类。
2. 题材切换后清空上一题材会话，避免跨题材污染上下文。
3. 成功显示来源和命中策略，失败不显示供应商原始错误。

### Task 3: V2 验证

**Steps:**
1. 运行 V2 LLM 专项测试。
2. 运行 V2 后端全量测试。
3. 运行 React TypeScript/Vite 构建。
4. 更新升级进度、升级方案和 V2 数据层文档，人工验收只指向 V2 页面。

### 运行态修复记录

- V2 后端端口 `8703` 已加载 `/api/v2/llm/theme-preview-chat`，前端 `5173` 代理链路正常。
- V2 后端显式使用项目根目录的 `config/llm_routing.yaml` 与 `config/task_registry.yaml`，不再依赖启动工作目录。
- `L0b_preview_chat` 已登记到 Agnes、DeepSeek、智谱三个 Key Slot，并将重试次数设为覆盖完整候选链。
- 降级占位文本不再作为成功结果缓存；供应商失败会按凭证、限流、网络、参数兼容等类别返回到 V2 页面。
- 初次运行审计曾发现 Agnes 订阅、DeepSeek 余额和智谱限流问题；更新 Agnes 凭证并重启后，V2 真实请求已由 `agnes_primary / agnes-2.0-flash` 成功返回，未走 `gateway_fallback`。

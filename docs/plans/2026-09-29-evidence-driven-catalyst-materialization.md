# 证据驱动正式催化事件实施计划

> **For Codex:** 逐项执行并在每一项后运行对应测试；不保留原始新闻直接物化正式催化事件的入口。

**Goal:** 让已确认的证据关系成为正式催化事件的唯一来源，并用统一生命周期函数供全部评分消费者在任意历史截点计算有效影响。

**Architecture:** 原始文本保留在新闻/证据事实层，关系审核是进入正式链路的唯一闸门。`catalyst_event_v2` 继续作为唯一正式读模型，但每行保存稳定关系来源、基础影响分和生命周期配置；查询层按 `as_of` 投影有效影响，评分模块不再自行重复衰减。

**Tech Stack:** FastAPI、Pydantic、SQLite、pytest、React、TypeScript。

---

### Task 1：定义催化事件效应契约（已完成）

**Files:**
- Create: `v2/backend/app/catalysts/effects.py`
- Modify: `v2/backend/app/catalysts/repository.py`
- Test: `v2/backend/tests/test_catalyst_effects.py`

1. 写测试：政策 `state` 与订单 `pulse` 在相同观察日有不同衰减；过期、未来和撤销事件不参与；基础影响分不随读取日期被覆盖。
2. 实现 `build_effect_profile`、`project_catalyst_event`、`is_formal_event_visible`。
3. `persist_catalyst_events` 统一写入正式来源、关系追溯、基础影响和生命周期元数据；`list_catalyst_events` 默认只读已确认关系物化的正式事件，并按 `as_of/end_date` 投影有效影响。
4. 运行 `pytest tests/test_catalyst_effects.py tests/test_catalyst_events.py -q`。

### Task 2：实现证据驱动正式物化（已完成）

**Files:**
- Create: `v2/backend/app/catalysts/evidence_materialization.py`
- Modify: `v2/backend/app/catalysts/evidence_preview.py`
- Modify: `v2/backend/app/api/evidence.py`
- Modify: `v2/backend/app/api/news_policy.py`
- Test: `v2/backend/tests/test_evidence_catalyst_preview.py`

1. 写测试：候选/拒绝关系零写入；confirmed 关系幂等写入；同一新闻关联不同目标时各自产生稳定事件；未来来源与字段不足草稿被排除。
2. 从 P8.8 抽取共享草稿构造函数，使预览与物化使用同一字段和排除规则。
3. 新增 `POST /api/v2/evidence/catalysts/materialize`；删除原始新闻 `POST /news-policy/catalysts/materialize`。
4. 物化后重读预览，返回新增、复用、更新、排除、生命周期和正式评分影响状态。
5. 运行证据、催化 API 专项测试。

### Task 3：让每日调度只消费确认关系（已完成）

**Files:**
- Modify: `v2/backend/app/scheduler/runs.py`
- Modify: `v2/backend/tests/test_scheduler.py`

1. 将 `catalyst_event_update` 从原始新闻批量扫描替换为 confirmed 关系正式物化。
2. 没有 confirmed 关系是正常空结果，不作为来源失败或整体阻断。
3. 对有字段缺口的 confirmed 关系返回可解释的 `partial`，不得写入正式表；同批字段齐备关系仍可独立物化，不能被待补关系整体阻塞。
4. 运行调度专项测试。

### Task 4：统一评分消费者的时间衰减（已完成）

**Files:**
- Modify: `v2/backend/app/themes/service.py`
- Modify: `v2/backend/app/themes/stages.py`
- Modify: `v2/backend/app/themes/opportunities.py`
- Modify: `v2/backend/app/themes/historical_chain_recompute.py`
- Modify: `v2/backend/app/themes/historical_stage_recompute.py`
- Modify: `v2/backend/app/themes/stage_batch.py`
- Modify: `v2/backend/app/signals/historical_linkage_recompute.py`
- Test: `v2/backend/tests/test_theme_stages.py`
- Test: `v2/backend/tests/test_chain_opportunities.py`
- Test: `v2/backend/tests/test_historical_chain_recompute.py`

1. 删除各消费者独自的 7 日额外衰减；保留 7/20/30 日业务窗口。
2. 每个消费者读取已投影事件的 `effective_impact_score`，并在来源明细中保留基础分、衰减、状态和关系 ID。
3. 验证历史目标日不会看到未来确认、未来发布或撤销后的事件。
4. 运行相关回归。

### Task 5：前端正式物化与可解释展示（已完成）

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/components/admin/EvidenceCatalystPreviewPanel.tsx`
- Modify: `v2/frontend/src/styles.css`

1. 在“催化事件预览”原地显示物化按钮、执行状态、写入/复用/排除数量。
2. 每张草稿展示 `pulse/state`、基础影响和当前截至日的有效影响；页面说明 confirmed 是唯一写入授权。
3. 物化完成后自动刷新预览，不跳转到其他模块。
4. 运行 `npm run build`。

### Task 6：回归、真实接口与文档收口（已完成代码与专项回归）

**Files:**
- Modify: `v2/docs/2026-09-22-news-policy-overseas-obsidian-integration-plan.md`
- Modify: `v2/docs/升级进度.md`

1. 运行 P8.9 专项、催化/评分/历史回放相关回归、Python 编译与 React 构建。
2. 用一个已确认真实关系验证：预览 → 正式物化 → 正式事件查询 → 题材/产业链读模型；确认重复操作不重复写入。
3. 记录真实验证范围、未覆盖边界和下一阶段 P8.10 的 LLM 分流前置条件。

### Task 7：关系审核历史与撤销边界（P8.9-C，已完成）

**数据契约：** 新增不可变 `evidence_relation_review_event_v2`。每次创建候选、确认、拒绝或替代都追加一条审核事件，包含生效时间、操作者类型、原因和替代关系。`evidence_relation_v2.review_status` 仅保留为**当前界面投影**，不是历史真相。

1. 历史读取传入 `as_of` 时，只读取观察截点前最后一条审核事件；没有审核账本记录的旧关系不能冒充历史已确认，必须重新审核后才可进入严格历史链路。
2. 正式催化事件按其 `evidence_relation_id` 读取同一历史截点的审核状态：撤销/拒绝/替代后当前不可见，撤销前的历史观察日仍可见。
3. 创建关系时自动写入 `candidate` 事件；人工审核在同一事务内追加事件并更新当前投影。相同状态的旧关系可由一次人工确认补齐“从现在起生效”的账本记录，不回填或猜测过去。
4. 增加“确认后可见、拒绝后当前不可见、拒绝前历史仍可见、无历史账本旧行严格排除”的回放测试；不得以当前状态重写旧日评分。
5. P8.10 的 LLM 候选只能创建 `candidate` 审核事件，不能跳过审核账本直接写入正式事件。

### 实施结论（2026-09-29）

P8.9-A/B/C 已完成。原始新闻批量正式物化入口与构造函数已经删除；所有正式消费者经同一仓储读取 confirmed 关系来源的事件，旧行不属于正式读模型。预览与写入按关系粒度处理：合格关系可直接写入，字段不足关系留在待补队列，不阻塞同批其他合格关系。历史读取不再依赖当前的单值关系状态，而是按审核账本投影对应截点的状态。

### Task 8：P8.9-C 审核账本与严格历史读取（已完成）

1. 新增 `evidence_relation_review_event_v2`，创建关系自动写入 `candidate` 审核事件；确认、拒绝和替代在同一事务中追加人工审核事件，再更新当前状态投影。
2. `list_evidence_relations(as_of=...)`、关系上下文、正式催化预览、正式物化和结构化解释都按审核事件账本读取历史状态。不存在账本记录的旧关系在严格历史查询中不参与，不会从当前 `review_status` 推断过去。
3. `list_catalyst_events(as_of=...)` 对每个正式事件再次核验其关系在该日是否 confirmed。拒绝或替代后的当前结果自动排除；拒绝前的历史截点仍保留可见性和原始有效影响。
4. 新增审核记录 API 和审核面板的“查看审核记录”折叠区，用户可直接看到生效时间、审核类型和理由。

验证：关系、历史边界、正式物化、催化事件、历史重算、异动归因、证据图、文本解释和知识变更集专项回归 `67 passed`；Python 编译检查和 React 生产构建通过。P8.9-C 现已完成。P8.10 仍只允许 LLM 提出候选和解释，不可绕过账本进入正式物化。

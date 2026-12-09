# P2.5 第三切片：证据候选统计与低置信度队列实施计划

> **Goal:** 为新闻候选关联审核台增加可复核的状态统计和低置信度队列，帮助用户优先处理不确定关系。

**Architecture:** 复用 `evidence_relation_v2` 的现有事实，不新增数据库表、不修改评分消费逻辑。后端提供同一筛选口径下的聚合统计，并让关系列表支持 `confidence < 0.70`；前端在证据审核页展示状态摘要和低置信度筛选，详情与确认/拒绝动作保持不变。

**Tech Stack:** FastAPI、SQLite、Pydantic、React、TypeScript、Vite、pytest。

---

### Task 1: 关系查询统计契约

**Files:**
- Modify: `v2/backend/app/evidence/repository.py`
- Modify: `v2/backend/app/api/evidence.py`
- Test: `v2/backend/tests/test_evidence_relation.py`

1. 固定低置信度阈值为 `0.70`，为关系列表增加 `confidence_lt` 过滤。
2. 新增只读 `get_evidence_relation_stats`，按当前 `match_method`、`target_type`、`as_of` 口径返回总量、审核状态分布、对象类型分布、关系类型分布和低置信度数量。
3. 暴露 `GET /api/v2/evidence/relations/stats`，静态路由必须置于 `/{relation_id}` 之前。
4. 测试统计、置信度过滤、非法阈值和 HTTP 返回结构。

### Task 2: 审核工作台摘要与队列

**Files:**
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/components/admin/EvidenceReviewPanel.tsx`
- Modify: `v2/frontend/src/styles.css`

1. 增加统计接口类型和请求函数。
2. 审核页显示候选总数、待审核、已确认、已拒绝、低置信度五项摘要。
3. 增加“质量筛选：全部 / 低置信度（<70%）”，切换筛选时清理右侧详情并重新读取列表和统计。
4. 空列表、接口失败、加载中和确认/拒绝后的统计刷新保持可读。

### Task 3: 验证与文档

1. 运行证据关系专项测试。
2. 运行 V2 后端全量测试和 React/Vite 生产构建。
3. 验证 `/api/v2/evidence/relations/stats` 实际返回；无候选时应返回零值而不是阻断。
4. 更新 `v2/docs/升级进度.md` 和 `v2/docs/2026-09-22-news-policy-overseas-obsidian-integration-plan.md`，明确 P2.5 第三切片完成、仍未接入正式评分。

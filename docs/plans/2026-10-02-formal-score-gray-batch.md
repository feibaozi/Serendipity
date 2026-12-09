# 正式评分并行灰度批量报告实施计划

> **For Codex:** 按任务顺序执行并逐项验证；本阶段只生成只读并行报告，不接入正式评分。

**目标：** 在已有单对象灰度预览之上，提供多对象、多观察日的确定性并行报告，供开发阶段和后续新版页面直接消费。

**架构：** 批量层只负责请求校验、逐条调用 `formal_score_gray_preview_v1`、汇总状态和生成稳定指纹，不复制准入、文本评分或灰度计算逻辑。不新增数据库表，不保存启用状态，不调用 LLM，不修改正式评分、动作信号、每日简报、回测或 Obsidian。

**技术栈：** FastAPI、Pydantic、现有证据灰度模块、pytest、SQLite 只读查询。

---

## 边界

1. 每个样本必须明确提供 `target_type`、`target_id`、`as_of`；`base_score` 可以缺省，但缺省时该样本只能返回阻断，不能补造正式分。
2. 同一对象同一观察日不得重复提交；重复样本直接返回请求错误。
3. 批量状态为：全部通过 `passed`、部分通过 `partial`、全部阻断 `blocked`。
4. 每个样本保留正式分、灰度分、调整值、准入阻断和停止原因；批量汇总不隐藏局部失败。
5. 报告固定返回 `read_only=true`、`formal_score_impact=false`、`llm_calls=0`、`writes_performed=false`。
6. 首轮开发验证使用 `topcon_cell`、`solar_pv`、`600499` 的五个正式开市日，15 个样本；但接口不把这三个对象写死。

## 施工步骤

### Task 1：失败测试

**文件：** `v2/backend/tests/test_formal_score_gray_batch.py`

覆盖：

- 三个对象的多日样本全部通过时，批量状态为 `passed`，统计数量和逐条结果完整；
- 某一条样本阻断时，批量状态为 `partial`，阻断原因保留，不能生成灰度分；
- 全部样本阻断时，状态为 `blocked`；
- 重复对象/日期被拒绝；
- 同样输入的确定性指纹稳定，且始终零写入、零 LLM 调用。

### Task 2：只读批量模块

**文件：** `v2/backend/app/evidence/formal_score_gray_batch.py`

实现 `build_formal_score_gray_batch_report(samples)`：

- 校验样本数量、字段和唯一性；
- 调用 `build_formal_score_gray_preview_report`；
- 汇总 `passed_count`、`blocked_count`、`review_required_count`、日期数和对象数；
- 对通过项保留预览，对阻断项保留阻断原因；
- 生成稳定指纹和固定零副作用字段。

### Task 3：后端接口

**文件：** `v2/backend/app/api/evidence.py`

新增：

```text
POST /api/v2/evidence/formal-score-gray-preview/batch
```

请求为 `samples` 数组，最多 30 条。接口只包装批量模块，不增加任何写入行为。

### Task 4：验证

- 运行批量专项测试和现有灰度/准入测试；
- Python 编译检查；
- 重启 V2 后端；
- 用真实 `solar_pv`、`topcon_cell`、`600499` 的多日同日正式分请求接口；
- 检查 15 条样本的状态、阻断传播和零副作用。

### Task 5：文档收口

更新一体化实施方案和 `v2/docs/升级进度.md`，记录 P8.19 的接口、真实结果和“仍未进入正式评分”的边界。

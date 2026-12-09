# 文本评分单对象灰度预览实施计划

> **For Codex:** 按任务顺序执行；本阶段只生成单对象并行预览，不启用正式评分。

**目标：** 在灰度设计准入通过的对象上，返回原正式分、文本灰度调整、灰度候选分和逐项规则，供后续人工评审。

**架构：** 复用 `formal_score_gray_design_v1` 的准入结果和 `text_shadow_score_v1` 的证据贡献，只替换灰度提案的权重与调整上限。接口不写数据库、不调用 LLM、不改变已有正式评分接口。

---

## 边界

1. 只有 `ready_for_gray_design` 对象可以返回灰度候选分；其他对象只返回阻断原因。
2. 灰度候选规则固定为 `net_pressure × 100 × 0.05 × conflict_multiplier`，调整限制在 `[-5, +5]`，最终分限制在 `[0, 100]`。
3. 结果标记 `preview_only=true`、`formal_score_impact=false`、`writes_performed=false`。
4. 不产生灰度任务、不保存启用状态、不接入每日闭环、动作信号、简报、回测或 Obsidian。

## 施工步骤

### Task 1：测试

创建 `v2/backend/tests/test_formal_score_gray_preview.py`，覆盖：

- 准入通过时返回原分、灰度分、调整值和规则；
- 准入阻断时不返回候选分；
- 调整按 `5%` 和 `5` 分上限计算，且全程只读。

### Task 2：后端计算模块

创建 `v2/backend/app/evidence/formal_score_gray_preview.py`，复用灰度设计报告，不复制准入逻辑。

### Task 3：API

新增：

```text
GET /api/v2/evidence/formal-score-gray-preview
```

参数与灰度设计接口一致：`as_of`、`target_type`、`target_id`、`base_score`、`limit`。

### Task 4：验证和文档

运行专项测试、编译检查和真实接口；更新一体化方案与 `v2/docs/升级进度.md`，确认仍未接入正式评分。

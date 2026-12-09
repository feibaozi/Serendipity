# 文本评分灰度设计实施计划

> **For Codex:** 按任务顺序执行并逐项验证；本计划只实现只读灰度设计报告，不接入正式评分。

**目标：** 在现有正式评分准入报告通过后，生成一份可审阅、可复算、不可直接放量的文本评分灰度设计提案。

**架构：** 新模块复用 `formal_score_readiness_v1` 和 `text_shadow_score_v1`，不复制计算逻辑、不新建数据库表。接口只返回设计版本、参数、灰度范围、停止条件和引用的准入报告；任何准入失败都返回明确阻断，不产生写入副作用。

**技术栈：** FastAPI、现有证据评分模块、pytest、SQLite 只读查询。

---

## 设计边界

1. 本阶段不修改正式评分表、题材评分、产业链机会评分、个股评分、动作信号、每日简报、回测或 Obsidian。
2. 不新增数据库表，不保存“灰度已启用”状态；设计报告由当前输入确定性生成。
3. 只允许已确认且通过人工质量闸门的关系参与未来灰度设计；候选、失败快照、过期审核和高冲突对象不能进入。
4. 灰度提案采用保守参数：文本调整权重 `5%`，最大绝对调整 `5` 分，单对象单日计算，先观察 `5` 个正式交易日。
5. `ready_for_gray_design` 只表示“可以评审这份设计”，不表示正式评分已经改变。

## 任务

### Task 1：写失败测试

**文件：** `v2/backend/tests/test_formal_score_gray_design.py`

覆盖三个场景：

- 所有准入项通过时返回可审阅提案，且包含版本、权重、上限、回滚条件以及 `formal_score_impact=false`；
- 历史样本或人工质量闸门未通过时返回 `blocked`，提案不可启用；
- 高冲突时保留 `review_required`，不能变成可启用设计。

### Task 2：实现只读设计模块

**文件：** `v2/backend/app/evidence/formal_score_gray_design.py`

实现 `build_formal_score_gray_design_report(...)`：

- 调用 `build_formal_score_readiness_report`；
- 对 `ready_for_gray_design` 生成固定版本的提案；
- 对 `blocked/review_required` 保留准入报告和阻断原因，提案 `enabled=false`；
- 返回稳定的计算规则、数据边界、灰度观察窗口、停止条件和回滚说明；
- 返回 `read_only=true`、`formal_score_impact=false`、`llm_calls=0`、`writes_performed=false`。

### Task 3：接入后端接口

**文件：** `v2/backend/app/api/evidence.py`

新增：

```text
GET /api/v2/evidence/formal-score-gray-design
```

参数与正式准入接口一致：`as_of`、`target_type`、`target_id`、`base_score`、`limit`。不增加前端按钮，本阶段直接用后端请求验收。

### Task 4：验证

- 运行灰度设计专项测试；
- 运行相关证据测试；
- Python 编译检查；
- 重启或单独启动 V2 后端后，用真实 `solar_pv`、`topcon_cell`、`600499` 请求接口；
- 确认当前对象仍不写正式评分，当前未满足准入时报告为阻断。

### Task 5：文档收口

更新：

- `v2/docs/2026-09-22-news-policy-overseas-obsidian-integration-plan.md`
- `v2/docs/升级进度.md`

记录实际准入结果、参数提案和未放量边界。

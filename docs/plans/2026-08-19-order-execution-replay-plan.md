# Phase D：订单执行重放第一切片

## 目标

把订单可行性观察转换成明确的订单语义说明，固定当前策略的订单时点：

- 入场意图：开盘执行（`market_open`）；
- 退出意图：收盘执行（`market_close`）；
- 排队模型：暂不建模（`queue_not_modeled`）；
- 部分成交：暂不建模（`partial_fill_not_modeled`）。

该层回答“按当前订单时点假设，哪一笔需要复核、哪一笔有完整观察证据”，但不声称已经模拟成交。

## 边界

本切片是执行语义重放，不是收益重算。它只读取已经写入回测摘要的订单观察，不修改仓位、价格、净值、回测准入或收益结算。
任何 `blocked_observation` 只转换成 `review_required`，不转换成真实拒单；固定 `hard_block_applied=false`。

## 实施步骤

1. 新增纯函数，把入场/退出观察映射为 `eligible_observed`、`review_required`、`unknown`。
2. 在 `a_share_fact_check_v1` 回测的摘要和 provenance 中写入重放版本、订单时点、队列/部分成交边界和状态计数。
3. 页面显示入场、退出和总体重放计数，并明确“待复核不等于已拒单”。
4. 补纯函数、持久化、前端构建和正式库只读验证。

## 验收标准

- `blocked_observation` 进入 `review_required`，不能显示为已成交或硬阻断；
- 完整覆盖且无相关事件进入 `eligible_observed`；
- `warning` 和 `unknown` 保留为待复核/未知；
- 摘要记录 `market_open`、`market_close`、`queue_not_modeled`、`partial_fill_not_modeled`；
- 回测收益、仓位数量和价格与重放前一致；
- 重复读取结果不产生外部请求或数据库写入；
- `hard_block_applied=false` 始终成立。

## 实施状态

2026-08-19 已完成纯规则、回测摘要/provenance、页面展示和测试接入。当前版本只保留执行重放证据，真实成交阻断仍未启用。

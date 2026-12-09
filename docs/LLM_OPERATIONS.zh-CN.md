# Serendipity LLM 运维说明

> 文档状态：存量系统 LLM 运维说明；V2 主线入口见 [v2/README.md](../v2/README.md) | Updated `2026-09-21`

## 1. 目的

这份文档说明 Serendipity 当前的 LLM 路由方式，以及后续增加更多模型、更多 key、更多自动发现任务时，应该如何配置、观察和排障。

## 2. 当前架构

核心组件包括：
- `core/llm/llm_gateway.py`：OpenAI 兼容网关
- `core/llm/key_pool.py`：key 槽位池，负责并发、RPM 和熔断
- `core/llm/task_router.py`：任务路由、去重、批处理、缓存和审计
- `core/llm/cache_control.py`：缓存失效控制
- `config/llm_routing.yaml`：路由与运行时配置

审计表：
- `llm_task_run`

## 3. 已经接入 router 的关键任务

目前关键任务包括：
- `L0a_domain_wizard`
- `L1_news_nlp`
- `L2_anomaly_narrative`
- `L3_international_mapping`
- `L5_daily_brief`

其中：
- 领域设计向导已改走 router
- 晨报已使用 `run_batch(...)` 做批量并发

## 4. llm_routing.yaml 怎么看

### 4.1 available_models

定义模型元信息：
- active
- endpoint
- API key 环境变量
- 上下文长度
- 成本
- JSON mode / reasoning 支持情况

### 4.2 routing

定义默认任务链和任务级 override。

### 4.3 llm_runtime

定义运行时行为，包括：
- `default_timeout_sec`
- `retry_count`
- `retry_backoff_sec`
- `max_workers`
- `governance_domain_workers`
- `governance_component_workers`
- `cache_enabled`
- `cache_ttl_sec`
- `key_slots`
- `task_preferences`

## 5. key slot 是什么

`key_slot` 是实际的调度单位，常见字段包括：
- `slot_id`
- `model`
- `max_concurrency`
- `requests_per_minute`
- `task_types`
- `priority`

## 6. 想加多把 key，怎么做

推荐步骤：
1. 确认模型已存在于 `available_models`。
2. 新增 `key_slot`，不要只改老槽位。
3. 为新槽位设置独立的：
   - `slot_id`
   - `max_concurrency`
   - `requests_per_minute`
   - `task_types`
4. 在环境变量中提供对应 API key。
5. 如有需要，在 `task_preferences` 中设置 `preferred_slots`。

## 7. 缓存怎么工作

当前缓存基于：
- payload hash 去重
- 成功结果复用
- 环境变化后的自动失效

缓存会在这些场景失效：
- `llm_routing.yaml` 发生变化
- 保存新的领域配置
- 候选治理合并进正式层

## 8. 在页面里看什么

入口：
- `系统管理 -> LLM 路由配置`

重点看：
- 槽位启用状态
- 活跃请求数
- 最大并发
- RPM
- 熔断状态
- 最近错误
- 最近任务成功率
- 缓存命中数 / 命中率
- 平均耗时
- 失败原因和命中策略

## 9. 常见问题

### 9.1 为什么一直走 fallback

优先检查：
- 槽位是否启用
- API key 环境变量是否存在
- `task_types` 是否限制了当前任务
- 模型是否在该任务链中可用

### 9.2 为什么缓存命中率很低

优先检查：
- prompt 是否足够稳定
- `cache_ttl_sec` 是否太短
- 领域配置是否频繁变化

## 10. 后续扩展原则

后面如果新增：
- 候选题材发现任务
- 候选链节点补充任务
- 治理报告生成任务

建议全部遵循：
- 统一走 `task_router`
- 避免散落 `gateway.chat(...)`
- 为每类任务定义稳定 `task_type`
- 能批量就优先 `run_batch(...)`
- 默认保留缓存和审计能力

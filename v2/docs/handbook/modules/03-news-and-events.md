# 模块 03 · 新闻与事件分析

> **前端入口**：独立一级业务入口 `新闻情报`（`/?view=news`：顶部 **3 Tab** 收敛「四桶收件箱 & 深读抽屉 / 懒加载未入图实体线索 / 对象影响与传导」+ 页面底部默认折叠的懒加载「处理记录与按需精读」`StandardProcessingRecords` 抽屉）及跨页投影（工作台抽屉 / 领域 `AnimatedBeam` / 个股 / 图谱，全站联动 `rev=4` 边角色与时滞徽标）；路由与槽位健康见 `系统管理 → 任务路由`；流水线观察见 `/?tool=visual-workbench`  
> **核对日期**：2026-12-30（在 `v2.11-news-intel-pro` 基础上完成：全通道接入统一 DPAPI LLM 凭证含可配 `context_window` 与主/备 402/429 切换、DeepSeek 图谱筛选**双轨上下文预算** + 中文 `0.9 token/字` 估算校准、`UD2` 顶部 3 Tab 收敛与 `StandardProcessingRecords` 懒拆、`manual-navigate` 单批 1–50 篇、`/text-research/ask` 追问上限 `32,000` 字符、`qdc_triage.py` 对齐 QDC `instrument_identity` 及 `text_research.py` 13 路由）  
> **动态进度参考**：[../05-status-and-gaps.md](../05-status-and-gaps.md)

---

## 一、模块定位与设计初衷

本模块负责将非结构化新闻/公告转化为**低成本、可追溯、无时间泄漏、与量化并列消费的对象级影响导航与按需深度研究**。

模块历经两阶段重要演进（见 `2026-10-30` 成本收敛专项）：
- **第一阶段（职责收敛）**：放弃昂贵的“逐对象自动 A/B 精读 + 数值打分”，改为**“文章级方向/机制轻导航（自动） + 用户触发按需多轮问答（手动）”**，且彻底剥离对量化总分的数值加减。
- **第二阶段（日常成本收敛）**：锁定 `源解析 v4 (source_low) + DeepSeek 非思考对象相邻装包筛选（JEV 保留） + Qwen 默认按需精读`，暂停本地替代与本地简卡部署，确保日常处理可控、可审计、首次成功永久冻结。

---

## 二、基本功能详细介绍与预期效果

### 2.1 多源增量采集与 QDC 新闻接入
- **常规增量采集**（`v2/backend/app/data_history/news_incremental.py`）：依次拉取 `akshare_news/news_cctv`、`datahubco/news`、`tushare_relay/news`、`tushare_relay/cctv_news`（入库 `news_policy_raw_v2`、`news_source_observation_v2`、`news_intake_state_v2`），单源失败保留 checkpoint 不阻断其他源；公告全文按需导入由 `news_policy/tushare_relay_announcements.py` 承接（不进日常调度）。
- **QDC 平台新闻接入**（`v2/backend/app/platform_data/news_import.py`）：按 `external_id` 从 `imai_news/full/*.parquet` 只读导入，单事务复用主库 3 新闻表并写 `qdc_news_{import,version,current,pending}`；区分“仅补 URL（复用原 `news_id`）”“正文权威更正（需 `authoritative_replacement=True`）”与“语义元数据变更（建新平台材料、保旧版本）”。

### 2.2 时间精度与可用时点守卫
- **入库守卫**（`platform_data/news_import.py:94-116`）：仅 `publish_precision == 'second'` 且显式带时区时写入 `published_at` 并置 `intraday_usable=True`；日级或未知时区强制 `published_at=None`、保留原元数据，绝不补零点。
- **批处理守卫**（`news_policy/batch.py:72-86`）：每篇活跃新闻进入模型前同时校验：`published_at <= source_cutoff`、`first_seen_at <= batch_started`，以及对 QDC 版本记录调用 `news_available_at_cutoff()`——缺 `available_time` 或缺 `source_timezone` 返回 `qdc_available_time_unknown` 并安全跳过（零模型调用）。

### 2.3 源解析 → 并行宏观共享 / 四通道筛选 → 轻导航 → 按需问答
1. **源解析 v4**（`event_profile.py`、`executors.py`）：每篇仅解析一次（`execution_mode='source_low'`），强校验抽取实体/动作/否定词为原句精确子串、数字/缩写字面原子不得凭空捏造，锁句段 span 哈希。
2. **并行分支 A：市场/宏观共享解释**（`driver_eligibility.py`、`market_drivers.py`、`driver_repository.py`）：一次性评估全目录权重节点资格，仅对 `include` 节点生成区分 `CN_A / US_EQUITY / GLOBAL_EQUITY` 的市场级共享解释（无数值分），防止宏观消息扩散污染每只个股。
3. **并行分支 B：四通道召回 + 有限图遍历筛选**（`recall.py`、`local_channels.py`、`traversal.py`、`screening_wire.py`）：
   - 局部四通道（`name`、`business`、`vector_raw`、`vector_event`）提供候选线索（未命中不作否定冻结）；
   - 沿发布图谱 `entry -> horizontal / vertical / company` 有限遍历，支持双路由执行器（DB 表 `news_screening_route_v2` 切换，同图未替代 run 锁死原执行器）：
     - **DeepSeek 筛选（当前默认）**（`deepseek_screening.py`）：官方 `deepseek-flash` + `thinking=disabled`，同 ready 前沿按 `(边类型, target_id, event_id)` 对象相邻装包并共享相同视图，启用**双轨上下文预算**（多题合包走 `28,000` 舒适轨，超长单题自动切换当前凭证 `context_window` 独占快车道，并采用中文 `0.9 token/字` 精准估算校准防误报超限）；
     - **JEV 筛选（保留可切回）**（`screening_executor.py`）：单包 ≤32 题，多题合包遵循 `CONTEXT_BUDGET=28000` 舒适轨、单题同样支持激活凭证 `context_window` 上限直通，超绝对上限仍拒不截断。
4. **文章级轻导航**（`navigation.py`，`article_navigation_v1`）：消费匹配当前画像版本的对象简卡（`require_card` 缺失即报错不偷生）与命中机制，单次文章级调用输出 `groups(direction, path, condition, objects) / excluded / unknown` 并永久冻结；不含 A/B 与数值分。
5. **按需多轮问答与强一致缓存**（`research.py`，`navigation_research_v1`；`api/text_research.py`）：用户对可见且非 `excluded` 导航对主动提问（支持最多 20 轮追问、单轮上限 `32,000` 字符，默认 `qwen` 非思考、可切 `deepseek` 或任意 DPAPI UI 凭证），按输入哈希 `navresearch_<sha256>` 持久化缓存。
6. **零模型只读投影**（`projections.py`）：`target_impacts` / `shared_impacts` / `brief_impacts` 均 `llm_calls=0, writes_performed=False, formal_score_impact=False`，仅沿显式绑定投影并去重，个股严格按 `stock_basic_v2` 身份匹配。

---

## 三、当前真实实现程度

| 能力项 | 证据等级 | 真实核实状态与源码依据 |
|---|---|---|
| 源解析 v4 / DeepSeek 对象相邻装包 / JEV 保留 / 轻导航 / 按需问答 / 宏观共享 / 只读投影 | `代码已实现` + `100% 真模型闭环已验` | 2026-12-10 完成单篇真实 `imai_news`（`cls_2552569`）隔离库全链闭环：DeepSeek 槽位 1 跑通 `source_low`/138 次筛选/47 对象 5 组正负因果轻导航/两域 `17+16-1=32` 去重/盘中 0 泄漏/二次 0 调用（实耗 `¥1.07`） |
| 独立「新闻情报」页 & 四桶收件箱 + 一站式深读抽屉（`?view=news`） | `代码已实现` + `隔离双主题浏览器已验（0 LLM）` | `qdc_triage.py` + `inbox_service.py` 提供 `GET /news-policy/inbox`（`direct/graph/macro/rest` 四桶 + `status=failed`）、`POST /qdc-import`（0 LLM 按日清洗导入并接入 `eod_update`，`news_limit` 默认 `300` 上限 `1000`）、`GET /inbox/{id}/detail`、`POST /manual-navigate` 与 `POST /retry-failed`（均强制 `confirm_paid_llm=true` 门禁 403、进程互斥与阶段复用，并已支持双轨上下文预算断点重连）；前端收敛为顶部 3 Tab + 底部默认折叠懒加载 `StandardProcessingRecords` 抽屉，挂载 `NewsDetailDrawer` 内嵌多轮按需精读（默认 `qwen` 可切 `deepseek` + 403 门禁 + `slot_health` 徽标） |
| `rev=4` 边角色融合与全站只读投影 | `代码已实现` + `离线单测 + 隔离浏览器已验` | `navigation.py` 向后兼容透传 `role_type/polarity/lag`（老边不注入多余 `None` 键，历史冻结 `packet_hash` 100% 兼容）；`projections.py` 与 `NewsDetailDrawer` / `NavigationImpactList` 只读展示 `rev=4` 边角色与时滞色标徽章（`llm_calls=0, writes_performed=False, formal_score_impact=False`） |
| 高质量「未入图高频实体线索」（反哺 M2） | `代码已实现` + `离线单测 + 隔离实库已验（0.38s · 0 LLM）` | `entity_clues.py` + `GET /unmapped-entity-clues` + 独立懒加载 `UnmappedEntityCluesPanel`（`6.84 kB`）：落实泛词/财报指标/宽基过滤与非 `[market]` 加权、同名异义语境切簇、已入图剔除与相似表达归并、只读 `wizard_seed` 一键预填跳转 `/?view=domain&section=config`（绝不直写 `standard_object_v2`） |
| DeepSeek 402 自动切槽与脱敏槽位健康实时联动 | `代码已实现` + `离线单测已验` | `deepseek_screening.py` 命中 402/401&403/429 或成功时实时回写 `slot_health.record_runtime_slot_status`，402 即禁故障槽位并切健康槽位重跑；`GET /text-research/slot-health` 严格零密钥泄露 |
| Relay 伪 200 `"404 Not Found!"` 诊断透传 | `代码已实现` + `离线单测已验` | `news_incremental.py` 与 `datahubco_news_import.py` 均已透出结构化 `kind="endpoint_not_found"` 与 `retry_after` |
| 旧后端托管知识补丁与旧证据路由清理 | `已完成物理下线` | 包 D1 已物理删除 `v2/backend/app/knowledge/`（18 文件）、42 条旧 `evidence.py` 路由与 4 条 `text_research.py` `knowledge/*` 路由 |
| 全量 1475+ 篇留存原文补匹配 | `按决策暂停` | 不作为当前前置，按用户要求保持暂停 |

---

## 四、与其他模块的互动边界

- **← 模块 02（领域与图谱）**：强依赖已发布 `matching_network_snapshot_v2`、版本匹配的对象简卡与分面向量；绝不读取未发布配置草稿。
- **→ 模块 01 / 04 / 07**：通过 `projections.py` 向工作台抽屉、领域 `AnimatedBeam`、个股研究与图谱工作台提供只读文本影响与共享宏观解释，**严格不介入任何量化总分**。
- **→ 模块 05 / 06**：情报收件箱详情已挂载 `<ResearchActionBar />`（仅预填单 Agent 或纯剪贴板复制 Obsidian 卡片）；旧后端托管 `app/knowledge/*` 已下线。
- **→ 模块 07（可视化工作台）**：`workflow.py` 将处理状态与 1024 条环形事件写入独立 `news_observation.sqlite3` 供实时光点展示；主库阶段表与租约供 V3/V4 只读回查。

---

## 五、与数据层的交互

- **主库核心表**：`news_policy_raw_v2`、`news_source_observation_v2`、`news_intake_state_v2`、`news_source_checkpoint_v2`、`news_archive_index_v2`、`news_event_profile_v2`、`news_driver_eligibility_v2`、`news_routing_scope_v2`、`news_screening_{task,call,run,consumption,supersession}_v2`、`news_navigation_{job,pair,lease,research}_v2`、`market_driver_reading_v2`；运行时动态表 `news_screening_route_v2`、`news_research_route_v2`；独立库 `news_observation.sqlite3`。
- **QDC 辅助表（与主库同事务）**：`qdc_news_{import,version,current,pending}`。
- **独立传输层**：`news_policy/model_transport.py` + `account_pool.py`（DeepSeek 16 并发/key，Typesafe 8 并发/key，Ark 8 并发全局）。
- **核心 API**：
  - `/api/v2/news-policy/*`（19 端点：含四桶 `GET /inbox`、`POST /qdc-import`、`GET /inbox/{news_id}/detail`、`GET /unmapped-entity-clues`、`POST /manual-navigate`、`POST /retry-failed`、处理记录、新闻流、窗口、归档、个人库收藏触发、Relay 公告全文）；
  - `/api/v2/text-research/*`（**13** 端点：`routes`、`slot-health`、`workflow-routes`、`POST /ask` 含 `confirm_paid_llm=true` 403 门禁与 `slot_health` 回写、`answers`，外加 7 条 DPAPI 统一 LLM 凭证与节点路由端点 `/llm-profiles*`、`/llm-task-routing/{task_id}`）；
  - `/api/v2/object-graph/{target-impacts,shared-impacts,node-impacts}`（只读投影，透传 `rev=4` `edge_roles`）。

---

## 六、当前保留的演进边界

1. **外部上游密钥与主备容灾**：全站新闻通道（`model_transport` / `deepseek_screening` / `research_routes`）已统一收敛至管理页 DPAPI 加密凭证池（ADR-21），支持逐节点主/备凭证 402/429 自动故障切换与 `slot_health` 实时脱敏体检，不再依赖手工维护 `.env` 密钥。
2. **全量历史新闻与自动化成本守卫**：保持全量历史补匹配与自动定时调用关闭，日常在 `?view=news` 手动勾选 1–50 篇高价值新闻并经 `confirm_paid_llm=true` 触发盘后轻导航。
3. **跨报道事件去重与单篇失败精细重试**：按按需演进路线保留为未来增强项。

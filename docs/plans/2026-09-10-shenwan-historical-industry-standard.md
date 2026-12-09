# 申万历史行业标准化实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将历史行业成员统一到申万 `tushare/index_member_all`，将同花顺 `tushare/ths_index` / `tushare/ths_member` 限定为当前监控和概念发现来源，消除历史回测把两个行业体系混用的风险。

**Architecture:** 两套体系分工，不做全量 THS↔SW 映射。历史行业归属、行业收益、行业贡献和严格回测只读取申万区间事实；当前异动雷达、概念监控和当前板块行情继续读取同花顺事实。跨体系只建立有证据的少量展示映射，不能进入严格计算。

**Tech Stack:** Python 3、FastAPI、SQLite、Tushare Pro、现有 V2 数据源审计/任务框架、pytest、React/Vite 数据源面板。

---

## 1. 已确认的边界

| 场景 | 唯一标准 | 允许来源 | 禁止行为 |
|---|---|---|---|
| 历史行业成员、历史行业归属 | 申万 | `tushare/index_member_all` | 用当前 THS 成员倒推历史；用名称相似替代成员事实 |
| 当前行业/概念目录 | 同花顺 | `tushare/ths_index` | 把 THS 当前目录当成历史行业目录 |
| 当前成员快照 | 同花顺 | `tushare/ths_member` | 声称它提供历史成员 |
| 当前板块日行情 | 同花顺 | `tushare/ths_daily` | 用申万成员表推导同花顺行情 |
| 历史行业回测与归因 | 申万 | `sector_membership_interval_v2`，主源 `tushare/index_member_all`；经过审核的补充事实可用 `reviewed/historical_industry_snapshot` | 读取 `sector_membership_v2` 的当前快照；回退到当前标签 |
| THS 行业与 SW 行业的页面跳转 | 有证据的有限映射 | 新增 crosswalk 事实 | 将近似映射用于收益、评分、准入或回测 |
| THS 概念与 SW 行业的关系 | 不建立标准映射 | 仍按各自体系独立展示 | 把概念强行转成 SW 行业 |

### 核心判断

不需要建立 777 个 THS 行业到 777 个 SW 行业的全量一一映射。两者分类口径、代码体系、层级和调整时间不一致，强行对齐会制造“看似完整、实际穿越”的历史数据。现有区间表已经是申万历史事实，主要工作是把读取边界固定下来，并让 UI 明确显示来源。

## 2. 目标数据契约

### 2.1 已有表的使用方式

不新增每日申万成员快照。历史成员用区间事实按点查询，避免把约 488 个交易日展开成数百万重复行。

| 表 | 角色 | 目标读写规则 |
|---|---|---|
| `sector_registry_v2` | 当前目录注册表 | 当前 THS 行业/概念目录；`source_id` 必须明确为 `tushare/ths_index` |
| `sector_membership_v2` | 日期快照 | 当前 THS 成员与异动日成员；`source_id` 必须明确为 `tushare/ths_member` 或已审核的当前成员源 |
| `sector_membership_interval_v2` | 历史行业事实 | 只承载申万行业区间；历史严格读取必须限定 `sector_type='industry'` 且 `source_id='tushare/index_member_all'` |
| `sector_daily_v2` | 当前板块行情 | 保留 THS 板块行情，不能与 SW 行业成员事实混为同一套行情身份 |
| `sector_source_audit_v2` | 来源能力审计 | 保存各来源是否具备当前成员、历史区间、层级和日期能力 |

### 2.2 统一读取对象

新增一个内部读取契约，不允许业务模块直接拼接上述表的模糊 SQL：

```text
HistoricalIndustryFact
  taxonomy = "shenwan"
  source_id = "tushare/index_member_all"
  sector_code
  sector_name
  level = l1 | l2 | l3
  stock_code
  in_date                 # 含
  out_date                # 不含，NULL 表示当前有效
  quality_status
  evidence = source_id + source_run_id + raw_json
```

```text
CurrentSectorFact
  taxonomy = "ths"
  source_id = "tushare/ths_member" | "tushare/ths_index"
  sector_type = industry | concept
  sector_code
  sector_name
  stock_code
  as_of_date
  quality_status
```

如果现有表字段已经能表达以上信息，优先复用 `source_id`，不增加重复的 taxonomy 列；只有发现同一张表无法可靠区分来源时，才直接调整现有 schema 并重建 V2 数据库，不保留隐式兼容分支。

### 2.3 有限 crosswalk 表

新增 `sector_taxonomy_crosswalk_v2`，只服务页面解释和导航：

```text
crosswalk_id
from_source_id           # 例如 tushare/ths_index
from_sector_type
from_sector_code
from_sector_name
to_source_id             # 固定指向 tushare/index_member_all
to_sector_type
to_sector_code
to_sector_name
relation_type            # exact | parent | partial | no_equivalent
confidence               # high | medium | low
evidence_json            # 来源、日期、人工说明
valid_from
valid_to
quality_status
```

规则：只收录用户关注领域、异动雷达实际出现的 THS 行业；概念不进入 SW 映射；`partial`、`low` 和 `no_equivalent` 只能展示，不能参与严格回测或评分。

## 3. 分阶段施工流程

### P0：冻结契约与现状基线

**目标：** 在任何写入前确认当前数据不会被错误重分类。

**修改文件：**

- `v2/backend/app/market_universe/industry_membership.py`
- `v2/backend/app/market_universe/sector_sources.py`
- `v2/backend/app/market_universe/sectors.py`
- `v2/db/schema.sql`
- `v2/backend/app/api/market_universe.py`
- `v2/backend/app/api/data_history.py`

**施工内容：**

1. 把 `SOURCE_ID = tushare/index_member_all`、`THS_INDEX_SOURCE_ID`、`THS_MEMBER_SOURCE_ID` 和 `reviewed/historical_industry_snapshot` 提升为唯一常量；历史严格读取只接受这两个申万历史来源。
2. 给历史区间查询增加强制来源条件；调用方不得只传 `sector_type='industry'`。
3. 给当前成员查询增加强制 THS 来源条件；当前异动雷达不再从历史区间表取成员。
4. 所有行业归属结果统一返回 `taxonomy`、`membership_source_id`、`strict_capable`、`evidence_status`。
5. 增加基线审计脚本，只读输出：行数、股票数、行业数、日期范围、来源数、重叠区间数、无效代码数、质量状态数。

**先写测试：**

- `v2/backend/tests/test_industry_membership_contract.py`
- `v2/backend/tests/test_sector_source_boundaries.py`

**验收门槛：**

- 历史查询返回的每一行 `source_id` 都是申万主源或已审核的申万补充源。
- 当前查询返回的每一行 `source_id` 都是 THS 当前来源。
- 没有任何查询路径把当前 THS 数据作为历史回退。

### P1：申万目录与历史区间事实核验

**目标：** 确认 2024-09-01 至 2026-09-07 官方时间线内，申万历史区间可以支持严格点时查询。

**修改文件：**

- `v2/backend/app/market_universe/industry_membership.py`
- `v2/backend/app/market_universe/industry_source_audit.py`（若现有探针逻辑可拆分，直接重构该模块）
- `v2/backend/app/api/market_universe.py`
- `v2/backend/tests/test_industry_membership_intervals.py`
- `v2/backend/tests/test_industry_source_audit.py`

**施工内容：**

1. 用 `is_new=Y/N` 分页读取 `index_member_all`，保持现有代理分页上限处理。
2. 校验 `ts_code/name/l1/l2/l3/in_date/out_date` 的完整性、代码格式和报告日期边界。
3. 保持 `out_date` 的“源端最后有效日 → 本地独占结束日”转换，只在一个入口转换。
4. 对每个股票、每个层级检查区间不能重叠；同一交易日必须至多命中一条有效记录。
5. 检查股票代码能连接 `stock_basic_v2`，名称用于证据展示，不作为身份键。
6. 复用现有 `replace_source=True` 的原子替换，禁止追加重复历史区间。

**必测日期与样本：**

- 首日：`2024-09-02`
- 中间日：从官方交易日历抽取一个 2025 年交易日
- 最新日：`2026-09-07`
- 至少 3 个申万层级、3 只股票、2 个发生过行业变更的股票

**验收门槛：**

- 源审计 `passed`，历史区间能力为真。
- 区间边界测试通过：`in_date` 当日有效，`out_date` 当日无效。
- 无重叠、无未来数据、无无效 A 股代码写入。
- 重复刷新前后行数、主键和质量结果一致。

### P2：历史消费者切换

**目标：** 让所有“历史行业含义”只走申万，不影响当前 THS 监控。

**修改文件：**

- `v2/backend/app/backtests/industry_attribution.py`
- `v2/backend/app/backtests/industry_curve.py`
- `v2/backend/app/market_discovery/evaluation.py`
- `v2/backend/app/market_discovery/attribution.py`
- `v2/backend/app/market_discovery/anomaly.py`
- `v2/backend/app/market_discovery/capital.py`
- `v2/backend/app/market_discovery/readiness.py`
- `v2/backend/app/market_discovery/candidate_chain_builder.py`
- 对应 `v2/backend/tests/` 下已有行业、异动、回测测试

**施工内容：**

1. 回测行业曲线、行业贡献和历史归因统一调用 `get_industry_membership_evidence` 的申万实现。
2. 当前异动排名继续调用 `sector_membership_v2` 的 THS 当前成员，不改成申万。
3. 反向候选生成保留触发板块的 THS 身份；候选的历史归因字段单独标记 `taxonomy=shenwan`，禁止把两者拼成一个“统一代码”。
4. 结果 provenance 增加：`taxonomy`、`source_id`、`strict_input`、`current_label_fallback=false`。
5. 删除历史模块中任何“找不到区间则读当前目录名称/当前成员”的分支；缺数据就返回明确阻断。

**验收门槛：**

- 同一回测在历史日期变更时，行业归属随申万区间变化，而不是随今天目录变化。
- 当前异动雷达仍能读取 THS 成员和 THS 日行情。
- 历史数据缺口显示 `historical_industry_membership_incomplete`，不伪造、不降级为当前标签。

### P3：有限 crosswalk 与页面解释

**目标：** 提供用户能理解的“当前 THS 行业 → 历史 SW 行业”导航，但不污染量化口径。

**修改文件：**

- `v2/db/schema.sql`
- `v2/backend/app/market_universe/sector_crosswalk.py`
- `v2/backend/app/api/market_universe.py`
- `v2/backend/app/api/data_history.py`
- `v2/frontend/src/` 下数据源/市场宇宙相关页面和 API 类型文件
- `v2/backend/tests/test_sector_taxonomy_crosswalk.py`

**施工内容：**

1. 新增 crosswalk 表和只读查询 API。
2. 第一批只收录用户当前使用的领域、异动雷达有实际出现的 THS 行业；不做全市场自动猜测。
3. 映射页面同时显示双方代码、名称、关系类型、有效期、证据和可信度。
4. 量化接口明确返回 `strict_eligible=false` 的映射行，前端不提供“用于回测”的按钮。
5. 概念板块不进入 crosswalk，避免把概念和行业混成同一纬度。

**验收门槛：**

- 展示映射可以导航到双方详情。
- `partial/low/no_equivalent` 永远不会进入历史收益、评分、回测。
- 没有证据的映射不允许保存。

### P4：质量面板与任务闭环

**目标：** 用户能一眼区分“当前板块能力”和“历史行业能力”。

#### P4.1 已完成：四层能力摘要与阻断语义收口

- 数据源工作台“数据覆盖与缺口”顶部展示历史 SW、当前 THS、有限 crosswalk 和业务影响四块摘要。
- `sector_taxonomy_crosswalk_v2` 概览返回已建立数、证据完整数、仅展示数和严格可用数。
- 历史 SW 覆盖不再与 THS 当前目录数量直接相除；缺少跨源对照只进入治理待办，不阻断已有 SW 历史回测。
- 跨源治理项没有补数任务入口，避免对无可验证来源的缺口反复发起请求。
- 受影响后端回归 `54 passed`，React/Vite 构建通过。

#### P4.2 已完成：证据与业务影响详情

四块能力摘要可在原地切换只读详情，展示来源 ID、覆盖日期、覆盖数量、质量状态、受影响页面和允许动作。详情复用已有覆盖与 crosswalk API，不复制数据、不新增表，不为跨口径治理项创建补数任务。

#### P4.3 已完成：人工验收

已确认四块能力卡、证据详情切换、缺口明细和治理项按钮边界符合预期，页面缩放下布局正常。P4 完成，进入 P5 最终回归与清理。

**修改文件：**

- `v2/backend/app/api/data_history.py`
- `v2/backend/app/scheduler/runs.py`
- `v2/frontend/src/` 数据源页面、质量面板、市场宇宙页面
- `v2/docs/V2数据层.md`
- `v2/docs/升级方案.md`
- `v2/docs/升级进度.md`

**页面分区：**

1. **历史行业能力（申万）**：区间行数、股票数、L1/L2/L3 覆盖、最早/最新日期、重叠数、严格可用状态。
2. **当前板块能力（THS）**：目录数、当前成员覆盖、板块日行情覆盖、缺失代码。
3. **跨体系导航映射**：已建立数量、证据完整数、仅展示数量、不可用于量化数量。
4. **业务影响**：明确哪些页面受阻，明确哪些页面仍可运行。

任务按钮只触发本区对应任务：历史行业回填不会重跑 THS 当前成员；当前板块补齐不会改变申万历史区间。

### P5：最终切换与清理

**目标：** 收敛为一套无歧义的生产读取路径。

**施工内容：**

1. 全量后端测试、类型检查、前端构建和只读真实源审计通过后，切换生产读取。
2. 删除旧的模糊读取分支和未使用的历史 THS 试验代码，不保留 migration/fallback。
3. 清理只用于探测的临时脚本和临时数据库；探针保留为正式只读审计脚本。
4. 更新三份文档的最终状态和数据来源说明。

**P5 实施结果（2026-09-10）：** 后端全量回归 `664 passed`，React/Vite 构建和 TypeScript 编译通过；静态读取审计确认历史消费者只使用申万/已审核历史区间，当前监控消费者继续使用 THS 当前事实。真实库只读审计确认共同结算范围为 `2024-09-01` 至 `2026-09-07`、实际开市日 `488` 天，资金流适用日 `473/473`，`15` 个关闭日为 `not_applicable`；crosswalk 为 `0` 条且不具备严格量化资格。临时回归目录已清理，正式只读探针保留。P5 完成，方案进入日常增量运行与观察阶段。

## 4. 不做的事情

- 不把 Choice 空返回解释为“没有成员”并写入空事实。
- 不把 THS MCP 当前查询结果伪装成历史日期结果。
- 不做全量 THS↔SW 自动名称相似映射。
- 不把 THS 概念板块映射为 SW 行业。
- 不把 `partial`、`low confidence` 映射参与严格评分、收益或回测。
- 不为了覆盖率把当前成员复制到过去日期。
- 不在本阶段开发机器学习调参、订单级数据或第二套行业体系的并行评分。

## 5. 交付顺序与完成条件

### 顺序

1. P0 契约冻结
2. P1 申万区间核验
3. P2 历史消费者切换
4. P3 有限 crosswalk
5. P4 质量面板
6. P5 清理与最终验收

### 进入下一阶段的硬门槛

- P0：所有历史/当前接口都能从返回值判断 taxonomy 和 source。
- P1：三组日期、边界、重叠和重复刷新测试通过。
- P2：回测只显示申万来源，当前雷达只显示 THS 来源。
- P3：映射有证据且不具备量化资格。
- P4：用户能在一个页面看到两套能力的覆盖和缺口。
- P5：后端回归、前端构建、真实只读审计全部通过。

## 6. 失败处理与停止条件

- Tushare 历史接口失败：任务为 `blocked`，不切换到 THS 当前数据，不写入。
- 个别股票名称缺失：保留代码事实，名称质量标记为 `partial`，不把名称当身份键。
- 区间重叠：整批不写入，输出股票、层级和冲突日期。
- SW 与 THS 无对应行业：crosswalk 写入 `no_equivalent` 或不写入，不影响两套体系各自运行。
- 当前 THS 缺板块：只影响当前监控对应代码，不阻断已有 SW 历史回测。

## 7. 预计验收样例

1. 在市场宇宙质量页查看：历史行业显示 `shenwan / tushare/index_member_all`，当前板块显示 `ths / tushare/ths_member`。
2. 查询 `2024-09-02`、中间交易日、`2026-09-07` 的同一股票，确认返回的是当日有效申万 L1/L2/L3。
3. 构造一段发生行业变更的股票区间，确认变更日前后行业不同且没有使用今天标签。
4. 执行一次历史回测，检查 provenance 中 `taxonomy=shenwan`、`strict_input=true`、`current_label_fallback=false`。
5. 打开异动雷达，确认当前 THS 板块仍能展示；缺失板块显示来源缺口而不是被申万数据补齐。
6. 打开有限映射列表，确认映射可以查看证据，但不存在参与回测或评分的入口。

## 8. 变更影响

本方案不会复制一套全量历史 THS 数据，存储增量主要是有限 crosswalk 和审计结果；申万历史区间继续采用现有紧凑模型。真正的行为变化是：历史行业计算会拒绝使用当前 THS 标签，缺少申万证据时明确阻断。

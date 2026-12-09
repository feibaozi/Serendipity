# Choice 历史行业回测口径替换实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将回测行业曲线与行业归因从申万历史区间切换为经过严格验证的 Choice 历史行业成员区间。

**Architecture:** 先利用现有 `choice_sector_membership_v2` 日成员事实和 `choice_sector_observation_v2` 观察台账，验证官方交易日覆盖、来源质量、L1/L2/L3 层级和父子链路，再把连续日快照压缩成 `sector_membership_interval_v2` 的 Choice 区间。对少数已确认没有 Choice 历史链路的股票，采用显式排除清单物化其余可验证范围；回测按自身持仓逐只执行 Choice 严格门槛，不读取申万回退。全部代码和数据门槛通过后，再评估清理申万区间。

**Tech Stack:** Python 3、SQLite、FastAPI、pytest、现有 Choice Quant 导入链路。

---

## 1. 固定契约

- Choice 历史行业来源统一为 `choice/sector`。
- 只使用 `industry_l1`、`industry_l2`、`industry_l3`，排除概念和风格板块。
- 历史区间采用 `in_date <= trade_date < out_date`，`out_date` 为独占日期。
- 只有 `choice_sector_observation_v2` 在目标日已核验、且对应成员事实为 `verified/passed` 时，才允许生成历史归属。
- 任何未观察到的日期都不能被邻近日期或当前成员补造。
- 每只股票每天至少有一条完整的 L1/L2/L3 归属链，且每条链的父子关系必须一致。
- 同一股票存在多条完整行业链时视为合法多归属；回测按完整链路等权拆分持仓权重，不能擅自挑选主行业。

## 2. 分阶段施工

### P0：审计与区间预览

**文件：**

- 新增 `v2/backend/app/market_universe/choice_industry_membership.py`
- 新增 `v2/backend/tests/test_choice_industry_membership.py`
- 新增 `v2/backend/scripts/audit_choice_historical_industry.py`

**内容：**

1. 以官方交易日历为分母，核对 Choice 行业板块观察是否逐日完整。
2. 读取已验证的 Choice 行业成员，按股票和日期构造每日 L1/L2/L3 归属。
3. 检查层级缺失、父子链断裂、合法多归属、质量状态和股票主数据匹配。
4. 只在目标范围通过时，将每日状态压缩为不重叠的历史区间；默认只预览，不写入。已确认的源缺口必须通过显式排除参数标记，不能静默丢弃。
5. 输出覆盖率、阻断原因、冲突样本和拟写入区间数量。

**门槛：**

- 目标区间内所有官方开市日均有完整 Choice 观察台账。
- 所有纳入物化范围的回测相关股票至少有一条完整的 L1/L2/L3 链；未纳入股票必须出现在排除清单中。
- 多归属被记录并可解释；无父链冲突、无越界日期、无未验证来源。

### P1：Choice 区间事实落库

**文件：**

- 修改 `v2/backend/app/market_universe/choice_industry_membership.py`
- 修改 `v2/backend/app/api/market_universe.py`
- 修改 `v2/backend/tests/test_choice_industry_membership.py`

**内容：**

1. 增加显式 `dry_run` / `write` 入口。
2. 写入仍复用 `sector_membership_interval_v2`，但来源固定为 `choice/sector`，不覆盖申万行。
3. 使用稳定的区间身份键和幂等 upsert；每个写入范围先完成全部分片审计，审计失败时禁止该范围写入。
4. 增加只读质量接口，展示 Choice 区间的日期、股票、层级和区间冲突。

### P2：回测消费者切换

**文件：**

- 修改 `v2/backend/app/market_universe/sector_source_contract.py`
- 修改 `v2/backend/app/market_universe/industry_membership.py`
- 修改 `v2/backend/app/backtests/industry_curve.py`
- 修改 `v2/backend/app/backtests/industry_attribution.py`
- 修改对应回测测试

**内容：**

1. 将严格历史行业来源唯一切换为 `choice/sector`；当前已在可验证范围启用，含排除股票的回测按严格门槛阻断。
2. 回测曲线和归因继续使用同一内部证据契约，不改前端调用方式。
3. provenance 改为 `taxonomy=choice`、`source_id=choice/sector`。
4. 删除历史行业计算中的申万来源读取和当前标签回退。
5. 用同一回测样本验证 Choice 结果的分组、收益贡献和严格准入。

### P3：申万历史区间清理

**前置条件：** P2 全量测试、真实库只读审计和人工回测验收均通过。

1. 先导出申万区间计数和回测结果摘要作为审计记录。
2. 仅删除 `sector_membership_interval_v2` 中申万来源行。
3. 再做全库来源审计，确认没有生产读取路径依赖申万。
4. 更新 `v2/docs/升级方案.md`、`v2/docs/升级进度.md`、`v2/docs/V2数据层.md`。

## 3. 停止条件

- Choice 历史观察不完整：停止，不生成区间。
- 任意股票层级重复或父链不一致：停止，不写入。
- 真实库中 Choice 区间覆盖不足：该股票范围严格阻断，不读取申万回退；其余已验证范围可继续使用 Choice。
- 切换后回测结果无法解释来源：停止清理申万数据。

## 4. 验收命令

```powershell
cd C:\Users\hexi\Desktop\VScode\Serendipity\v2\backend
pytest -q tests/test_choice_industry_membership.py
python scripts/audit_choice_historical_industry.py --start-date 2024-09-02 --end-date 2026-09-07
```

审计脚本默认只读；只有 P0 报告通过后，才允许增加 `--write` 执行 P1。

## 5. 2026-09-16 执行结果与当前边界

本轮按分片方式完成两年 Choice 历史行业区间审计和物化。官方区间为
`2024-09-02 → 2026-09-07`，共 `488` 个开市日；在排除两个已确认没有
完整 Choice 历史行业链路的股票后，`25/25` 个 30 日分片严格通过，写入
`407,189` 条 `source_id=choice/sector` 区间，重复区间身份键为 `0`。

排除清单仅用于历史源物化范围，不是回退来源：

- `302132`：Choice 行业成员事实在目标早期历史不存在，本地历史状态还存在
  当前主表回退痕迹，不能据此补造历史行业；
- `688047`：Choice 直连接口和已落库事实均只从 `2026-08-17` 附近开始出现
  行业链路，早期区间没有可验证的 Choice L1/L2/L3 路径。

回测行业曲线和行业归因代码已切换为只读 Choice 区间，并保留严格输入门槛：
不含上述股票的真实样本已生成曲线和归因；含上述股票的历史回测会明确阻断，
不会再读取申万区间作为静默回退。多行业完整归属继续按完整路径等权拆分。

因此当前阶段不是“删除申万后全市场无条件可回测”，而是“Choice 已成为回测
消费者主源，按持仓范围严格准入”。申万区间仍保留在
`sector_membership_interval_v2` 作为审计证据，P3 清理暂不执行。

## 6. 下一步

1. 对 `302132`、`688047` 做一次 Choice 历史行业字段的定向复核；没有源证据就
   保持未覆盖，不用当前分类、申万分类或邻日状态填补。
2. 对一组不含排除股票的既有回测做页面人工走查，确认曲线和归因详情展示
   `source_id=choice/sector`、`taxonomy=choice`。
3. 只有当待处理股票获得可验证 Choice 链路，或被明确列入不可回测范围后，
   才评估是否清理申万区间；清理仍必须是独立的一次性操作。

本轮报告保存在 `v2/backend/output/choice_historical_industry_audit_20260916.json`
和 `v2/backend/output/choice_historical_industry_materialization_20260916.json`。

## 8. 2026-09-18｜全市场来源审计改为 Choice-only

原全市场来源审计仍然通过 Tushare 的 THS/SW 接口做只读探测，虽然不写正式事实，但会让用户
误以为“来源审计”与正式业务使用的是同一套口径。现已完成收口：审计接口保留原 URL 与
请求参数，内部只读取固定 Choice 目录、Choice 点时成员、Choice canonical 板块日行情和
Choice 历史行业区间。

审计输出的四个来源层固定为 `choice/sector/catalog`、`choice/sector/daily`、
`choice/sector/membership`、`choice/sector/history`，报告仍使用统一的 `sources` 数组，
因此页面无需增加第二套交互。`page_size`、`max_pages` 仅保留请求结构，不再触发远程分页。

本地真实验收以 `2026-09-10` 完成：Choice 目录 `893` 条，canonical 日行情 `878` 条，
`15` 个确认空集按系统规则计入已解析覆盖，最终 `893/893`；当前成分和历史区间均为通过。
审计为只读，不写入、不使用 THS/SW 回退。旧来源表、旧审计工具和受保护历史证据仍按清理
闸门保留，不能因为审计迁移完成就执行物理删除。

### 连续稳定性验收闸门

在进入旧表结构清理前，使用 `v2/backend/scripts/audit_choice_stability.py` 对多个交易日逐日
执行 Choice-only 审计。每个交易日必须同时检查目录、点时成员、canonical 板块日行情和历史行业
区间；任何旧来源标识会直接使结果失败，单日质量退化则整体标记为 `degraded`。该工具只读，
不触发补数和数据库写入。
底层全量审计失败、报告声明非只读或发生写入时，该日期直接失败，不允许仅凭子来源状态通过。

工具必须先复用官方交易日历判断目标日是否开市。非 A 股开市日统一返回
`not_applicable`，不进入板块来源审计和失败统计；开市日才检查 Choice 目录、点时成员、
canonical 日行情与历史行业区间。这样可以区分“市场当天没有行情”和“Choice 源事实缺失”，
避免非交易日触发无效补数或错误阻断。

当前阶段的稳定性基线为 `2026-08-03 → 2026-09-10` 的连续 `28` 个 A 股开市日：
`28/28` 通过，无降级、无失败、无写入。后续每日生产追加最新开市日即可；若出现
降级或失败，应先定位 Choice 源事实和 canonical 物化，不得通过 THS/SW 回退掩盖。

### 每日生产门禁

每日闭环的依赖顺序固定为：市场宇宙 → Choice 点时成员 → Choice canonical 板块日行情 →
市场与题材分析。市场宇宙成功但 Choice 两阶段尚未形成结果时，核心输入门禁不得继续读取
上一交易日板块数据；成员或 canonical 任一失败/阻断时返回
`choice_sector_pipeline_not_ready`。局部 `partial` 允许完整子集继续分析，但必须把
`choice_sector_pipeline_partial` 写入本轮警示，并将数据刷新阶段标记为 `partial`。

该门禁只复用现有 `pipeline_run_v2` 任务台账，不新建表、不复制事实、不切换来源；修复动作仍
沿用 Choice 成员更新和 Choice canonical 重试任务。

### 每日闭环状态展示

每日闭环进度面板同步展示 `core_input.choice_sector`，包括 Choice 总状态、成员观察状态和
canonical 物化状态。该展示只消费已有任务摘要，不新增存储、不在前端重算，也不改变
`choice_sector_pipeline_not_ready` 与 `choice_sector_pipeline_partial` 的门禁语义。

### 历史目标日的资讯边界

每日资讯任务区分历史目标日和当前生产日：历史目标日没有源端历史观测时，返回
`not_applicable` 并保留 `news.target_date_source_not_ready` 证据，不计入实时数据刷新失败；
当前生产日没有可用资讯时仍返回 `degraded/source_not_ready`，并保留可重试动作。该规则只
调整任务状态解释，不补造历史资讯、不改变分析输入门禁。

## 7. 2026-09-17｜全链路来源审计第一步

本轮先修正清理闸门：旧接口或历史质量模块即使被标记为“审计用途”，仍然算作
待复核消费者，不能让清理脚本仅凭目录白名单直接判定为可删除。现在只要存在
`audit_only_hits` 或 `explicit_legacy_hits`，审计状态就是 `review_required`，
`physical_cleanup_allowed=false`；只有无任何旧来源引用且正式业务测试通过时，
才允许执行独立的数据清理操作。

下一步按模块迁移剩余正式读取点，优先处理板块日行情质量面板和历史数据浏览
接口；迁移后再缩小旧来源白名单，而不是通过扩大白名单掩盖旧读取路径。

## 8. 2026-09-17｜板块日行情正式入口迁移完成

本轮完成板块日行情质量链路的第一批迁移：质量总览和板块日行情质量接口改读
Choice canonical，官方覆盖矩阵的同名业务键也改为统计 Choice canonical 日期，
并返回 `record_layer=canonical`、`source_id=choice/sector` 和旧原始审计表名。
`sector_daily_v2` 不再参与正式质量判断。

真实库验证 `2026-09-10` 为 `893/893` 已结算（`878` 个指标行 + `15` 个确认空板块），
官方区间 `2026-09-02 → 2026-09-07` 覆盖 `4/4`。专项测试 `39 passed`。

剩余工作是把板块缺口修复任务从旧 THS 适配器迁移到 Choice canonical 重算，并复核
旧维护入口；在此完成前，申万历史行业区间和旧审计表不执行物理删除。

板块缺口任务的迁移已完成：修复动作直接调用 Choice canonical 物化，按点时成员和
个股日线证据幂等重算；旧 THS 适配器不再写入正式结果。专项 `42 passed`，全量后端
回归 `804 passed`。后续只剩旧维护/导入入口审计，以及在不影响审计证据的前提下重新
评估申万历史区间的物理清理。

## 9. 2026-09-17｜旧维护入口收口完成

全市场板块页面已切换为 Choice 固定目录和 Choice 调度任务；板块成员缺口修复也统一
创建 `choice_sector_membership_update` + `choice_sector_canonical_update`。旧 THS 目录、
成员批任务、成员回填和旧板块日行情写入接口不再执行写入，只返回明确的停用码和替代动作。

历史 THS/SW 记录暂不删除，仍作为审计证据。下一阶段只做清理前只读审计与人工确认，
不再扩展旧口径的业务能力。

## 10. 清理闸门最终口径

清理前不再用单一 `review_required` 状态混淆两类动作。`audit_choice_cutover.py` 输出：

- `physical_cleanup_allowed`：允许清理已经确认不再作为正式输入的旧事实行；
- `schema_drop_allowed`：允许删除旧表结构，要求审计/浏览路径也已迁移，且没有历史证据。

2026-09-17 真实库只读结果为：旧当前事实可清理行数 `0`，历史复核证据 `8,563` 行，
后者全部受保护；因此不执行删除，保留旧空表结构。Choice 目录、成员、观察和 canonical
不受本阶段影响。后续每日流程不再写入 THS/SW，只有专门的表结构迁移计划才会重新评估
`schema_drop_allowed`。

## 11. 2026-09-18｜688047 定向源复核结论

使用真实 Choice Quant API 对 `004014`、`004014001`、`004014001002` 三层行业板块逐日复核
`2024-09-02 → 2026-09-10`，共 `490` 个交易日、`1,470` 次只读请求。`688047.SH` 在有效
响应中首次出现于 `2026-08-17`，与本地 `choice_sector_membership_v2` 的 `18` 个有效交易日
和三条层级区间一致；更早日期没有得到可验证的 Choice L1/L2/L3 成员链路。

复核过程中 Choice 偶发返回 `10000009 / no data`，相同板块和日期重试可能恢复成功，说明该错误不能
直接作为空成员事实。因而本轮不使用探测失败覆盖已有数据、不写入伪造成员、不切换 THS/SW；现有
`source_boundary` 保持有效。该结果意味着 `688047` 早期不是待补的普通行情/成员缺口，而是 Choice
历史行业分类的可验证边界；显式持仓范围仍应严格提示未覆盖，全市场审计则按有限边界排除对应日期。

## 12. 2026-09-18｜边界展示与重试加固落地

本轮将源边界从“只存在于后端审计结果”提升为用户可读的业务状态：新增 Choice 边界查询接口，
全市场板块页面以独立折叠区展示股票、不可用区间、可验证起点和处理原则。边界不会再和普通
数据缺口共用一条黄色告警，也不会改变显式股票范围的严格准入。

Choice 访问策略改为：`10000009 / no data` 仍记录为无观测，但先执行有限指数退避重试；重试
耗尽后只有在同一交易日存在其他合法 Choice 响应时，才将其确认为空集。持久化层增加条件
upsert，已结算成功观察不能被失败响应覆盖，避免网络瞬断污染已完成历史事实。

只读审计结果：正式旧来源引用 `critical_hits=0`、`explicit_legacy_hits=0`；仍有审计/浏览路径
引用旧对象，且 8,563 条历史证据受保护，因此只允许确认“旧当前事实可清理”，不允许删除旧表结构。

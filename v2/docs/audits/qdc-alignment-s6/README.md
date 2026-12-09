# 包 S6（M2 权威身份切源 + M3 新闻双分支守卫 + 包 8 实数小批验证）验收回执

- **验收日期**：2026-12-10
- **执行范围**：`v2/docs/handbook/08-qdc-alignment-construction-sop.md` 包 S6（M2 证券权威身份切换、M3 `imai_news` 导入与日级/盘后双分支守卫、授权 G3 精选 2 篇 2026-12 真实新闻隔离库小批验收）
- **红线核验**：原 `data/serendipity_v2.db`、`D:\数据\QDCData`、正式 `D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`、`.env`、`D:\个人知识库` 全程零修改/零污染；所有写入均在隔离副本 `_tmp/qdc-alignment-s6/` 完成。

---

## 1. M2 证券权威身份切换与两域图谱一致性

- **改造点**：
  - `v2/backend/app/object_graph/stock_preparation.py`：配置 `SERENDIPITY_MARKET_DB` 时优先只读查询 `qdc_market.sqlite:instrument_identity`（6,034 条权威身份，含上市日与状态），仅未配置新市场库时回退旧 `stock_basic_v2`。
  - `v2/backend/app/domains/securities.py`：`bind_generated_securities` 与 `generation_security_candidates` 同口径优先消费 `instrument_identity`。
- **实测结果（隔离实数验收）**：
  - 指向 D 盘 `qdc_market.sqlite` + 隔离 `serendipity_app.sqlite` 副本，解析 `300308.SZ -> 中际旭创`、`600519.SH -> 贵州茅台` 均命中 `source=qdc/instrument_identity`。
  - `ai_server` 与 `data_center_infrastructure` 两域统一图谱维持 `revision=3`、`readiness=ready`（90 个对象、196 条边，全部有效绑定完整可读）。

---

## 2. M3 `imai_news` 导入与双分支时间守卫

- **改造点**：
  - `v2/backend/app/platform_data/news_import.py`：新增 `select_news_from_partitions`（支持 `source` 过滤、`exclude_reposts=True` 去重转发、日期范围、指定 `external_ids`、SHA-256 校验）与 `news_qdc_time_metadata`，升级 `news_available_at_cutoff` 支持 `mode="intraday_strict"` 与 `mode="eod_research"`。
  - `v2/backend/app/news_policy/{event_profile,driver_repository,lifecycle,pipeline,batch,daily,executors}.py`：全链透传 `mode` / `intraday_strict` / `target_eod_date`：
    - `intraday_strict=True` 对日级/未知时区 `imai_news` 硬阻断（0 模型调用，不伪造盘中 `published_at`，数据库中 `published_at` 保持 `NULL`）；
    - `mode="eod_research"` 按 `available_date <= target_eod_date` 放行，并强制标 `intraday_usable=False`、`time_scope="eod_research_only"`、`time_scope_notice="仅日级/盘后研究口径，不用于盘中时序"`；
    - 冲突参数 `mode="eod_research"` + `intraday_strict=True` 显式抛出 `ValueError("conflicting_intraday_strict_and_eod_mode")`。
  - `v2/backend/app/news_policy/{navigation_views,projections}.py` 与前端 `StandardTargetImpacts.tsx` / `NavigationImpactList.tsx` / `api/client.ts`：
    - 投影层新增 `intraday_strict=False` 参数，`intraday_strict=True` 时彻底剔除 `intraday_usable=False` 条目（0 盘中泄漏）；
    - 盘后/工作台只读视图展示 `仅日级/盘后研究口径，不用于盘中时序` 横幅与 `· 仅盘后研究` 标签；支持 6 位纯代码回查 `qdc_market.sqlite:instrument_identity`。
- **离线单测结果**：
  - `v2/backend/tests/test_qdc_alignment_s6.py`（3/3）+ `v2/backend/tests/test_platform_news_import.py`（15/15）= **18/18 全部通过**。

---

## 3. 授权 G3：2026-12 真实 `imai_news` 小批贯通验收（包 8）

### 3.1 样本选择（严格精选 2 篇，未批量跑 29,551 条全量，未重跑旧新闻）

从 `D:\数据\QDCData\imai_news\full\2026-12.parquet`（29,551 条，`is_repost=False` 28,351 条）按 `source="cls"`、`is_repost=False` 精选 2 篇 AI 算力/昇腾相关原文导入隔离副本 `_tmp/qdc-alignment-s6/serendipity_app_s6.sqlite`：

| 外部 ID | 内部 `news_id` | 标题摘要 | `available_date` | `published_at`(DB) | `intraday_usable` |
|---|---|---|---|---|---|
| `cls_2552569` | `9a52e4fc27a5...` | 华为昇腾产业链概念火热 多家公司业绩兑现待验证 | `2026-12-04` | `NULL`（不伪造盘中时刻） | `False` |
| `cls_2552606` | `5ebb89d05215...` | 国金证券：端侧AI处于厚积薄发蓄势期 | `2026-12-04` | `NULL`（不伪造盘中时刻） | `False` |

### 3.2 真实模型执行与幂等实测（按四级证据如实披露）

1. **Run 0（`intraday_strict=True` 硬阻断实测）**：
   - `selected_count=0`，2 篇均以 `invalid_source_time` 阻断；**0 模型调用、0 账本写入**。
2. **Run 1（`mode="eod_research", target_eod_date="2026-12-04"` 真实 LLM 调用实测）**：
   - `cls_2552569`：
     - **真实 `source_low`（`news_event_profile_v2`）成功（1/1）**：稳定抽取 9 个结构化事件（含“国内算力供需偏紧”“昇腾平台头部模型生产级推理验证”“晶圆制造与 HBM 供应瓶颈”等）。
     - **真实 `driver_eligibility`（`news_driver_eligibility_v2`）成功（1/1）**。
     - **真实 DeepSeek 候选筛选（`news_screening_call_v2`）成功完成 4 批调用 / 99 条筛选任务**。
     - 随后外部上游返回 **HTTP 402（`deepseek_official` 账号余额不足）** 与 **HTTP 403（`volcengine_ark` 权限拒绝）**，剩余筛选与轻导航按契约安全中止（无静默降级）。
   - `cls_2552606`：`source_low` 因同一外部上游 **HTTP 402 / HTTP 403** 安全中止。
   - **护栏执行**：严格遵循 `06-operations-and-guardrails.md §二.4`，未对 402/403 付费上游进行盲目重试。
3. **Run 2（重复执行幂等实测）**：
   - 同参数再次运行，`news_event_profile_v2`、`news_driver_eligibility_v2`、`news_screening_run_v2` 对已完成冻结阶段新增调用量均为 **0**。
4. **复用真实冻结 `source_low` / `driver_eligibility` 的下游全链隔离实数验收**：
   - 在隔离副本 `_tmp/qdc-alignment-s6/serendipity_app_s6_full_e2e.sqlite` 上保留 `cls_2552569` 真实模型产出的冻结事件画像（9 事件）与驱动资格，接离线确定性筛选与轻导航执行器验证全下游链路：
     - 首轮运行完成全部筛选与轻导航，写入 `news_navigation_pair_v2`（命中跨两域共享对象 `obj_57861ef4ce1d445aa3c74469942b2377 / AI服务器整机`）；
     - **重复执行 Run 2 全部 5 阶段新增调用量严格为 0**（`source=0, eligibility=0, shared=0, screening=0, navigation=0`）；
     - **两域投影与跨领域对象去重**：`target_impacts(ai_server)` 命中 1 项、`target_impacts(data_center_infrastructure)` 命中 1 项，`brief_impacts()` 去重后仅展示 1 条共享对象记录（无重复）；
     - **盘中零泄漏**：`brief_impacts(intraday_strict=True)` 命中 **0** 条；
     - **简报引用贯通**：`build_daily_research_brief(trade_date="2026-12-08", text_as_of=...)` 的 `data.domain.text_impact` 准确引用 `cls_2552569`，且明确携带 `has_eod_only_items=True`、`intraday_usable=False`、`available_date="2026-12-04"` 与 `time_scope_notice="仅日级/盘后研究口径，不用于盘中时序"`。

---

## 4. 证据等级结论与待外部充值补测项

| 能力项 | 证据等级 | 结论 |
|---|---|---|
| M2 证券身份切换 `qdc_market.sqlite:instrument_identity` | 隔离实数验收 | 通过（两域图谱 revision 3 ready） |
| M3 `imai_news` 选择性导入与幂等去重 | 离线单测 + 隔离实数验收 | 通过（18/18 单测 + 真实 2026-12 parquet） |
| M3 双分支守卫（`intraday_strict=True` 0 调用 vs `eod_research`） | 离线单测 + 隔离实数验收 | 通过（0 盘中泄漏、前端与报告显式提示） |
| 包 8 真实模型小批贯通（`source_low` → 筛选 → 轻导航 → 投影 → 报告） | 部分真模型实测 + 全链隔离实数验收 | `cls_2552569` 真实 `source_low`/`driver_eligibility`/4批99条 DeepSeek 筛选通过，因外部上游 402/403 中止；下游全链去重、报告引用与二次 0 调用已复用真实冻结画像闭环验证。待充值 DeepSeek / 修复 Ark 权限后可补跑 1 次单篇真模型轻导航即达成 100% 真模型闭环。 |

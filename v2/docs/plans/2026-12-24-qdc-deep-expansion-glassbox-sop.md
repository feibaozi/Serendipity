# Serendipity V2 · QDC 深度数据拓展与「06 外部参考 + 玻璃箱」分包施工 SOP

> **文档角色**：经 2026-12-23~24 多轮需求对齐（含 `/grill-me` 逐项拍板）后确立的正式分包施工计划。覆盖 QDC `109` 库 / `157.44 GB` 沉睡与半沉睡核心矿藏的重组计算、全站玻璃箱透明展示、独立第 6 一级战区「06 外部参考」及 4 类研究主体的人工研究备注/外部影响源气泡闭环。  
> **严格红线**：`D:\数据\QDCData` 永为只读；施工验证严禁写入正式 D 盘双库（全程隔离于 `_tmp/<tag>/`）；正式 `serendipity_app.sqlite` 幂等建表须走显式人工门禁 `EG1`；自动调度关闭；默认 `llm_calls=0`（所有可选 LLM 研判严格走 `confirm_paid_llm=true` 403 门禁）；Obsidian 导出保持纯前端剪贴板零写盘（ADR-10）；主包 `index-*.js < 500 KB`；新增代码 `0 ': any'`。

---

## 一、已拍板的全局设计宪法（所有分包必须遵守）

1. **玻璃箱辅助研究铁律（Glass-Box Constitution）**
   - **拒绝一切黑箱打分与黑箱荐股**：禁止输出不可拆解的“综合推荐分/买卖信号”；所有派生分析均以**客观事实数值 + 历史滚动分位 + 构成拆解明细 + 原始算式代入**呈现，由用户自主判断。
   - **全站统一 `<GlassBoxExplainCard />` 四层结构**：
     - Layer 1：事实观测值与历史分位带；
     - Layer 2：构成拆解图或明细表（Top-N 贡献源、逐只 ETF、逐家调研机构、逐项利差等）；
     - Layer 3：数学公式 + 当日代入真实数值的算式；
     - Layer 4：QDC 数据血缘（源数据集、最新日期、`available_date` 披露滞后提示与失效边界）。
   - **默认展开与视觉层级规范（已拍板）**：
     - **总览/盘面类页面**（盘面总控驾驶舱、情绪页）：计算过程区**默认折叠**，点击「查看计算过程与拆解」展开，保持首屏清爽；
     - **深度研究类页面**（个股尽调、量化单因子检验、外部参考详情抽屉）：核心拆解表**默认展开**，但必须置于**弱对比度区分底框与次级字色**（双主题专用语义 CSS Token `--glassbox-bg` / `--glassbox-border` / `--glassbox-fg`）中，与主结论视觉分层而不抢戏。
2. **外部参考资产解耦 + 人工气泡连接原则（已拍板）**
   - 不对用户的领域或个股做脆弱的自动模糊挂载（避免误配与维护成本）；
   - 单独设立左侧主导航**第 6 一级战区「06 外部参考」（`?view=global_ref`）**，完整接入 `KeepAlivePane` 保活与分层导航历史，内置 **6 大外部源分类**，采用「**默认 0-LLM 规则玻璃箱解读 + 透明品类→板块/产业链影响字典 + 关联本地新闻佐证 + 可选手动 LLM 专题研判（403 门禁）**」；
   - 在全部 **4 类研究主体（领域整体 / 产业链节点与标准对象 / 个股尽调 / 假设账本研究项目）** 挂载统一的 **「个人研究备注 + 外部影响源气泡区」**：
     - 支持编写用户自己的 Markdown 研判备注；
     - 点击「+ 增加外部影响源」从 6 大 QDC 实库分类目录搜索添加，并可为单个气泡填写一句可选「传导理由」；
     - 气泡本身展示**轻量实时状态摘要**（如 `🟠 沪铜 CU · 贴水+2.1%`、`🔵 NVDA · +3.4%`），点击弹出**右侧玻璃箱详情抽屉**（完整图表、算式拆解、受影响板块提示与「前往 06 外部参考」直达链接）；
     - 个人备注与气泡持久化于 `serendipity_app.sqlite`（自动受既有 `personal_backup.py` WAL 一键冷备保护，并同步汇入纯前端剪贴板 Obsidian 研究卡片）。
3. **存储分层与磁盘红线**
   - 轻量日频宏观/人气派生宽表 → 扩展 `D:\数据\SerendipityDATAbase\market_cockpit.sqlite`（总增幅 `< 40 MB`）；
   - ETF PCF 每日穿透被动流 & 高频微观结构 6 特征（5 年 PIT 面板） → 写入 `D:\数据\SerendipityDATAbase\quant_lake/` 独立 Parquet 分区（总增幅 `~220 MB`）；
   - 个股解禁/大宗/调研/金股/股东户数、制裁清单、HS6 关税、美股 13F、港股 CCASS、183 维正交照妖镜 → **DuckDB 按需零拷贝直读 `D:\数据\QDCData`**（`0 MB` 新增磁盘占用）。

---

## 二、分包施工总览（包 `E0` – `E7`，严格按序推进）

| 包号 | 名称 | 核心目标与产出 | 后端 / 数据库改动 | 前端改动 | 预计独立提交 |
|---|---|---|---|---|---|
| **`E0`** | **玻璃箱底座与个人研究备注表基建** | `<GlassBoxExplainCard />` 双主题规范、`user_research_note_v1` & `user_external_signal_link_v1` DDL 与 CRUD API、Obsidian 卡片扩展 | `schema_app_core.sql` 新增 2 张轻量个人资产表 + `app/research_notes/` 模块 + `/api/v2/research-notes/*` | `GlassBoxExplainCard.tsx` + 双主题 CSS 变量 + `obsidianCard.ts` 扩展 | 1 原子提交 |
| **`E1`** | **模块 A：宏观股债 ERP × 跨市场利率/通胀/政策共振** | 盘活 `cn_rate_cn`（10 子表）+ `cn_fx_1d` + `imai_macro/market_policy_climate_daily` | `market_cockpit.sqlite` 新增 `market_macro_erp_panel` + 同步/查询接口 | 盘面总控「宏观股债锚」卡片 + 行情深度底盘叠加新增 4 项宏观指标 | 1 原子提交 |
| **`E2`** | **模块 C：筹码供给排雷 × 机构暗线共振雷达** | 盘活 `cn_restricted_release`(至2034)、`cn_block_trade`、`cn_holder_num`、`cn_top_holders`、`cn_fund_holdings`、`cn_governance(stk_surv/broker_recommend)` | `app/stock_research/chip_and_inst.py`（DuckDB 只读直查）+ 个股/全市场榜单接口 + 量化解禁回测过滤 | 个股尽调「筹码供给与机构暗线」默认展开双栏拆解卡 + 盘面雷达 3 榜单 + 量化过滤勾选 | 1 原子提交 |
| **`E3`** | **模块 B：ETF 每日 PCF 穿透被动资金流引擎** | 重组 `cn_etf_pcf`(3.31GB) × `imai_etf` × `cn_etf_adj` 精确算出全 A 股每日 ETF 被动净买入 | `quant_lake/etf_passive_flow/` PIT 增量构建器 + 个股逐只 ETF 算式拆解 API + 第 6 开箱因子 `etf_passive_flow_5d_ratio` | 个股尽调默认展开逐只 ETF 拆解表 + 盘面资金矩阵 Top20 榜 + 量化因子中心注册 | 1 原子提交 |
| **`E4`** | **模块 D：人气拥挤度四象限 × 热词 × 可转债 T+0 联动** | 盘活 `cn_theme_heat`(4 子表) × 筹码/主力 + `cn_cb_1d/1m/tick/adj` | 情绪拥挤度四象限与概念热度 API + 个股热词与正股/转债分时对比 API | 情绪页四象限散点图 + 个股尽调热词云 & 正股/可转债 1m 分时抢跑对比图 | 1 原子提交 |
| **`E5`** | **模块 E（上）：独立第 6 一级战区「06 外部参考」** | 新建 `?view=global_ref`，独立展示并玻璃箱解读 6 大外部源 + 板块/产业链影响提示 + 本地新闻佐证 + 可选 403 门禁 LLM 研判 | `app/global_ref/`（6 分类 DuckDB 只读查询 + 0-LLM 规则解读引擎与透明品类→板块字典 + 按需 LLM 端点） | `SideNav` 第 6 战区 + `GlobalRefPage.tsx`（6 Tab 懒挂载 `KeepAlivePane` + 历史栈） | 1 原子提交 |
| **`E6`** | **模块 E（下）：4 类研究主体「个人备注 + 外部影响源气泡区」** | 落地人工备注 +「+ 增加外部影响源」弹窗 + 实时摘要气泡 + 右侧玻璃箱详情抽屉 + 冷备/Obsidian 贯通 | 批量气泡实时状态摘要接口 `/api/v2/global-ref/snapshots` + 6 分类统一目录搜索 `/api/v2/global-ref/catalog` | 通用 `<ResearchNoteAndSignalsCard />` & `<ExternalSignalDetailDrawer />` 挂载 4 类主体 | 1 原子提交 |
| **`E7`** | **模块 F & 全站总收口：高频微观结构 6 特征 + 183 维正交照妖镜 + 验收同步** | 离线蒸馏 `cn_tick`/`stocks_1m`/`stocks_5m` → 6 组日频特征 + `cn_factor_daily` 183 维防换皮正交检验 + 全站双主题验收与手册同步 | `quant_lake/microstructure/` 增量蒸馏器 + `quant_studio` 183 维相关性与正交残差 IC 检验 API | 量化单因子页默认展开「183 维正交照妖镜」+ 极值点直跳当日 `1m` 分时回放 + 手册同步 | 1 原子提交 |

---

## 三、逐包详细设计、接口契约与验收门禁

### 包 `E0`：玻璃箱 UI 底座与个人研究备注 / 外部影响源表基建

#### 1. 后端与数据库设计
- **Active Schema（`v2/db/schema_app_core.sql` 新增 2 张表，严格幂等 `CREATE TABLE IF NOT EXISTS`）**：
  1. `user_research_note_v1`：
     - `subject_type TEXT NOT NULL`（枚举：`domain` | `chain_node` | `standard_object` | `stock` | `research_event`）
     - `subject_key TEXT NOT NULL`（如 `ai_server`、`ai_server::l2_high_speed_optical_module`、`300308.SZ`、事件 ID）
     - `note_markdown TEXT NOT NULL DEFAULT ''`
     - `updated_at TEXT NOT NULL`
     - `PRIMARY KEY (subject_type, subject_key)`
  2. `user_external_signal_link_v1`：
     - `link_id INTEGER PRIMARY KEY AUTOINCREMENT`
     - `subject_type TEXT NOT NULL`
     - `subject_key TEXT NOT NULL`
     - `source_category TEXT NOT NULL`（枚举：`commodity` | `shipping_energy` | `us_equity` | `hk_ccass` | `tariff_sanction` | `macro_rate`）
     - `source_key TEXT NOT NULL`（如 `CU`、`BDI`、`NVDA`、`00700.HK`、`USA:854231`、`SANCTION:30882`、`CN_ERP_300`）
     - `display_label TEXT NOT NULL`
     - `rationale_note TEXT NOT NULL DEFAULT ''`（用户可选填写的一句话“传导理由”）
     - `sort_order INTEGER NOT NULL DEFAULT 0`
     - `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`
     - `UNIQUE (subject_type, subject_key, source_category, source_key)`
- **API 端点（`v2/backend/app/api/research_notes.py`，纯本地读写，0 LLM）**：
  - `GET /api/v2/research-notes/{subject_type}/{subject_key}`：返回该研究主体的个人备注与已挂载气泡列表；
  - `PUT /api/v2/research-notes/{subject_type}/{subject_key}`：幂等保存个人 Markdown 备注；
  - `POST /api/v2/research-notes/{subject_type}/{subject_key}/signals`：新增或更新一条外部影响源气泡（含 `rationale_note`）；
  - `DELETE /api/v2/research-notes/{subject_type}/{subject_key}/signals/{link_id}`：移除气泡。
- **个人资产冷备联动**：核验 `v2/backend/app/platform_data/personal_backup.py` 将自动覆盖 `serendipity_app.sqlite` 中的这两张新表（无需额外写盘逻辑）。

#### 2. 前端设计
- 新增 [GlassBoxExplainCard.tsx](file:///c:/Users/hexi/Desktop/VScode/Serendipity/v2/frontend/src/components/ui/GlassBoxExplainCard.tsx)：
  - Props：`title`, `defaultExpanded: boolean`, `formula?: string`, `substitution?: string`, `breakdown?: ReactNode`, `lineage: { datasets: string[]; asOfDate?: string | null; availabilityNote?: string; limitations?: string[] }`；
  - 样式规范：在 `v2/frontend/src/styles/` 中新增双主题语义变量 `--glassbox-bg`（浅色偏柔和青灰/暖灰 tint，暗夜偏低饱和度深靛蓝底框）、`--glassbox-border`（虚线或细实线弱边框）、`--glassbox-fg`（次级清晰字色），保证深度页默认展开时**主次分明、绝不喧宾夺主**。
- 扩展 `v2/frontend/src/utils/obsidianCard.ts`：所有纯剪贴板 Markdown 生成器增加可选 `personalNote` 与 `externalSignals` 段落（0 写盘，严守 ADR-10）。

#### 3. 包 `E0` 验收门禁
- 离线单测：CRUD 幂等性、非法 `subject_type`/`source_category` 422 校验、Obsidian 纯文本生成；
- 前端 `tsc -b && vite build` 零错、`0 ': any'`；更新路由计数测试；原子提交。

---

### 包 `E1`（模块 A）：宏观股债定价锚 × 跨市场利率 / 通胀 / 政策共振

#### 1. 后端数据源与精确计算（`0 LLM`）
- **QDC 源表（已核验）**：
  - `cn_rate_cn/bond_yield`（`中债国债收益率曲线` 1Y/10Y/30Y、`中债中短期票据收益率曲线(AAA)` 10Y）；
  - `cn_rate_cn/lpr`、`cn_rate_cn/shibor`；
  - `cn_rate_cn/us_treasury_yield`（10Y/2Y 美债名义）、`cn_rate_cn/us_real_yield`（10Y TIPS 实际利率）；
  - `cn_fx_1d`（美元/人民币等汇率）；
  - `cn_valuation_1d` × `cn_index_cons`（沪深 300 成分股市值加权 `PE_TTM` 与 `DV_TTM`，若某日成分股缺失则降级为中证全市场中位数并在 `lineage` 透明声明）；
  - `imai_macro/market_policy_climate_daily`（`policy_total`, `monetary_cnt`, `regulation_cnt`, `enforcement_cnt`）。
- **派生表与公式**：
  - 在 `market_cockpit.sqlite` 新增表 `market_macro_erp_panel`（主键 `trade_day`，随 `sync_market_cockpit` 幂等增量构建，约 `< 5 MB`）：
    - `hs300_pe_ttm`, `hs300_earnings_yield_pct = 100 / hs300_pe_ttm`, `hs300_dv_ttm`
    - `cn_10y_yield`, `cn_1y_yield`, `cn_aaa_10y_yield`, `erp_pct = hs300_earnings_yield_pct - cn_10y_yield`, `div_spread_pct = hs300_dv_ttm - cn_10y_yield`
    - `cn_term_spread_bp = (cn_10y_yield - cn_1y_yield) * 100`, `cn_credit_spread_bp = (cn_aaa_10y_yield - cn_10y_yield) * 100`
    - `us_10y_yield`, `us_10y_real_yield`, `us_breakeven_10y = us_10y_yield - us_10y_real_yield`, `cn_us_10y_spread_bp = (cn_10y_yield - us_10y_yield) * 100`
    - `erp_pct_rank_5y`, `erp_pct_rank_10y`（滚动历史分位）
    - `policy_total_20d_ma`, `monetary_cnt_20d_ma`, `regulation_cnt_20d_ma`（不合黑箱总分）。
- **API 扩展**：
  - `GET /api/v2/workspace/cockpit/macro-erp?trade_date=...&limit=250`（返回序列 + 当日完整拆解算式字段）；
  - `ALLOWED_OVERLAY_FIELDS` 新增 4 项可叠加指标：`erp_pct`、`cn_10y_yield`、`cn_us_10y_spread_bp`、`us_10y_real_yield`，自动复用 `/cockpit/bars` 叠加副图。

#### 2. 前端落位与玻璃箱展示
- **盘面总控 → 今日驾驶舱**：新增「宏观股债锚（ERP × 利率/通胀/政策）」紧凑卡片（ECharts SVG 呈现 ERP 曲线 + 近 10 年 20%/50%/80% 分位带；下方 `<GlassBoxExplainCard defaultExpanded={false} />` 默认折叠，展开显示当日真实代入算式与四维利差表）。
- **盘面总控 → 行情与资金深度**：「叠加市场底盘副图」下拉菜单自动出现上述 4 项宏观锚，可与宽基日周月 K 线上下对照。

#### 3. 验收门禁
- 离线合成单测验证 ERP、期限利差、信用利差、盈亏平衡通胀公式与缺失降级（ADR-02 绝不补零）；
- 真只读 `D:\数据\QDCData` 隔离构建 `market_cockpit.sqlite` 冒烟实测 + 前端构建零错。

---

### 包 `E2`（模块 C）：筹码供给排雷 × 机构暗线共振雷达

#### 1. 后端 DuckDB 只读引擎（`0 MB` 新增库、`0 LLM`）
- 新增 `v2/backend/app/stock_research/chip_and_inst.py`：
  - **单股全景查询 `get_stock_chip_and_inst_intel(symbol, as_of_date)`**：
    1. **未来解禁排期**（`cn_restricted_release/share_float`）：严格 PIT `ann_date <= as_of_date AND float_date > as_of_date`，汇总未来 30 / 90 / 180 天 `float_ratio` 与 `float_share`，并按 `share_type`（首发/定增/股权激励）列出**逐笔明细（含解禁日、股东名、类型、占比）**；
    2. **近 20 日大宗交易**（`cn_block_trade`）：金额加权折价率、累计占流通市值比 + **逐笔大宗明细**；
    3. **股东户数趋势**（`cn_holder_num`）：严格按 `shareholder_cnt_ann_date <= as_of_date` 取近 4 期，返回连续变动率与户均持股额；
    4. **机构实地调研**（`cn_governance/stk_surv`）：近 30 天 vs 过去 12 个月月均调研倍数 `surv_surge_ratio`、按 `org_type` 分类统计 + **具体调研日期与机构名单**；
    5. **券商月度金股**（`cn_governance/broker_recommend`）：当月推荐券商家数、连续入选月数（「新晋共识」vs「连推拥挤」）+ **推荐券商清单**；
    6. **季报底仓参考**（`cn_fund_holdings/stock_fund_summary` & `cn_top_holders/free_top10`）：显式标注 `report_period` 与 `announce_date` 季报滞后提示，绝不伪装实时持仓。
  - **全市场榜单查询 `get_market_chip_inst_radars(trade_date)`**：
    - ① 本月券商金股新晋共识 Top30；② 近 30 日机构调研飙升 Top30；③ 未来 30 日高比例解禁（`float_ratio >= 3%`）预警清单。
- **量化工作坊回测过滤扩展**：在 `v2/backend/app/quant_studio/backtest_vectorized.py`（或规则过滤器）支持可选参数 `exclude_unlock_30d_ratio_gt`（如剔除未来 30 日解禁 > 5% 标的，严格按 `ann_date` 防未来函数）。

#### 2. 前端落位与玻璃箱展示
- **个股验证 → 个股尽调**：新增「筹码供给与机构暗线」双栏玻璃箱卡片——**深度页默认展开**（`defaultExpanded={true}`，使用 `--glassbox-bg` 弱底框区分），左栏展示未来解禁日历条 + 逐笔解禁/大宗明细表，右栏展示机构调研名单 + 券商金股推荐机构 + 股东户数阶梯图，并附季报滞后血缘声明。
- **盘面总控 → 板块发现雷达**：新增轻量切换区展示「金股共识 / 机构调研飙升 / 未来30日解禁排雷」三张榜单，点代码直达个股尽调。

#### 3. 验收门禁
- 离线单测严格验证 PIT 过滤（未来 `ann_date` / `shareholder_cnt_ann_date` 不可泄漏）、零解禁/零调研优雅空态、量化过滤开关生效；前端构建零错。

---

### 包 `E3`（模块 B）：ETF 每日 PCF 申赎清单穿透 → 全 A 股被动资金流引擎

#### 1. 后端 PIT 重组计算（`0 LLM`）
- **核心算法（已对 `cn_etf_pcf` 实库验证）**：
  - 剔除 `cn_etf_adj` 中存在份额拆分/合并的日期（防止拆分误算为巨额申购）；
  - $\Delta \text{CU}_{e,t} = (\text{Shares}_{e,t} - \text{Shares}_{e,t-1}) / \text{creation\_redemption\_unit}_{e,t}$；
  - $\Delta Q_{e \to i, t} = \Delta \text{CU}_{e,t} \times \text{quantity}_{e,i,t}$（仅纳入非“必须现金替代”条目，现金替代单独统计透明披露）；
  - 汇总每只 A 股每日 `passive_flow_yuan`、`broad_etf_flow_yuan`（宽基）、`sector_etf_flow_yuan`（行业主题）、`passive_turnover_ratio`（占当日成交额比）、`passive_float_ratio`（占自由流通市值比）及 5 日/20 日滚动累计。
- **增量物化与按需拆解**：
  - 新增 `v2/backend/app/quant_studio/etf_passive_flow.py`，按年增量物化 5 年日频面板至 `D:\数据\SerendipityDATAbase\quant_lake\etf_passive_flow\YYYY.parquet`（约 `~80 MB`），并在管理页手动 `qdc_eod_update` 提供可选勾选；
  - 单股明细接口 `GET /api/v2/stocks/{code}/etf-passive-flow?trade_date=...`：通过 DuckDB 对当日 `cn_etf_pcf` + `imai_etf` 实时还原 **Top 15 贡献 ETF 的逐行算式明细**（`etf_code`, `name`, `delta_cu`, `qty_per_cu`, `est_flow_yuan`, `substitution_flag`）；
  - 全市场榜单接口 `GET /api/v2/workspace/cockpit/etf-passive-leaders?trade_date=...`：返回当日被动净流入/流出 Top20 个股与申万一级行业汇总。
- **量化工作坊第 6 个开箱独门 PIT 因子**：注册 `etf_passive_flow_5d_ratio`（5 日累计 ETF 被动净流入 / 5 日累计成交额），写入 `serendipity_factors.py`（附完整公式与文献/直觉卡片）。

#### 2. 前端落位与玻璃箱展示
- **个股验证 → 个股尽调**：新增「ETF 被动资金穿透」卡片（**默认展开**逐只 ETF 贡献明细与 `ΔCU × 每CU股数 × 收盘价` 实时算式区，弱底框区分，旁注份额披露日与允许现金替代口径说明）。
- **盘面总控 → 行情与资金深度（6 路资金矩阵内）**：新增「ETF 被动买盘穿透榜（个股 Top20 & 行业汇总）」。
- **量化工作坊 → 因子中心**：可直接检验/回测第 6 个开箱 PIT 因子。

#### 3. 验收门禁
- 离线单测验证 `cn_etf_adj` 拆分日剔除、`substitution_flag` 过滤、宽基/行业分桶汇总、以及与 `cn_etf_pcf` 实库 `510300` 样本算术对齐；前端构建零错。

---

### 包 `E4`（模块 D）：人气拥挤度四象限 × 个股逻辑热词 × 可转债 T+0 领先联动

#### 1. 后端 DuckDB 只读查询（`0 LLM`）
- **情绪拥挤度四象限（`GET /api/v2/workspace/cockpit/heat-crowding?trade_date=...`）**：
  - 联合 `cn_theme_heat/em_hot_rank` + `em_hot_up` + `em_keyword` + `cn_mainflow_1d` + `cn_chips`，输出人气/飙升 Top100 标的的客观三维坐标（`current_rank`, `rank_change`, `main_net_inflow_ratio`, `winner_rate`, `top_keywords`）及 `em_concept_board` 当日概念热度 Top15，并显式返回 `coverage_start_date`（诚实标注 2026 年中起步）。
- **个股热词与正股/可转债分时联动（`GET /api/v2/stocks/{code}/heat-and-cb?trade_date=...`）**：
  - 返回该股 `em_keyword` 近期热词及热度轨迹；
  - 若该正股存在关联存续可转债（通过 QDC 转债基础/名称映射匹配），查询 `cn_cb_1m` × `stocks_1m`（及 `cn_cb_tick`）计算当日分时涨跌幅叠加序列与分钟级领先滞后相关系数 $\rho(\Delta r_{\text{cb},t-k}, \Delta r_{\text{stock},t})$（$k=1,2,3,5$ 分钟）。

#### 2. 前端落位与玻璃箱展示
- **盘面总控 → 情绪、连板与龙虎榜**：新增「人气飙升 × 主力流向 × 获利盘」ECharts SVG 四象限散点图（坐标轴透明标注，无黑箱情绪分，配折叠玻璃箱口径说明）+ 每日概念热度 Top15。
- **个股验证 → 个股尽调**：顶部展示该股「东财逻辑热词标签」；若存在关联可转债，展示「正股 vs 可转债 1m 分时联动」折线图与领先滞后相关系数拆解表（默认展开、弱底框）。

#### 3. 验收门禁
- 离线单测覆盖无转债个股优雅空态、四象限坐标拼接与 `coverage_start_date` 透出；前端构建零错。

---

### 包 `E5`（模块 E 上）：独立第 6 一级战区「06 外部参考（`?view=global_ref`）」

#### 1. 后端架构（`v2/backend/app/global_ref/`，0 污染双库）
- **6 大外部源分类只读查询服务**：
  1. `commodity`（`cn_spot_basis/cmes_spot`、`cn_futures_inventory`、`cn_futures_receipt`、`cn_opt_commodity_1d`）：输出 56 品种基差率、近 3 年基差分位、20 日仓单去库率与商品期权 IV；
  2. `shipping_energy`（`imai_shipping`、`imai_eia`、`imai_usda`）：9 大航运指数（BDI/BCI/HRCI/WCI 等）、核心能源库存/产量与农产品平衡表；
  3. `us_equity`（`us_stocks_1d`、`us_fundamentals/us_ratios`、`imai_insthold` 1.70GB 13F）：美股核心科技/医药/工业龙头 K 线、毛利率/ROE/EPS 趋势、最新季报 13F 持有机构家数变化与知名机构增减持明细（附 `accession` 公告号与 45 天披露滞后提示）；
  4. `hk_ccass`（`hk_daily`、`hk_fin_statements`、`cn_hk_ccass/ccass_hold`）：港股核心科技/红利/A+H 标的股价与 CCASS 持股比例 5D/20D 变动曲线；
  5. `tariff_sanction`（`intl_tariff/tariff_hs6_current`、`intl_trade_measures/sanction_entity` & `gta_interventions`）：按经济体（USA/EU）查询 HS6 关税税率与 301/附加条目数；按中英文关键词检索制裁实体，**原样展示 `name`, `alt_names`, `source`, `programs`, `remarks`**；
  6. `macro_rate`（复用包 `E1` 的中/美债曲线、TIPS 实际利率、盈亏平衡通胀、ERP、离岸汇率）。
- **0-LLM 规则玻璃箱解读引擎 + 透明品类→板块/产业链映射字典**：
  - 维护可读、可查的 `app/global_ref/impact_rules.py`（JSON/Python 结构化字典，绝非黑箱）：
    - 每条规则给出「**触发条件（如：基差率 > 历史 80% 分位 且 20 日仓单去库 > 10%）→ 客观解读（现货偏紧特征）→ 可能影响的 A 股板块/产业链类型（如：上游铜矿/冶炼、电力设备、AI 算力高速铜缆）**」；
    - 同步对本地 `serendipity_app.sqlite` / QDC `imai_news` 执行 0-LLM 关键词检索，附带最近 5 条相关新闻作为佐证；
  - **可选手动 LLM 专题研判端点** `POST /api/v2/global-ref/ai-brief`：严格执行 **`confirm_paid_llm=true` 403 门禁**，统一接入 ADR-21 DPAPI 凭证池与 `slot_health`，默认 `llm_calls=0`。
- **统一目录与详情接口**（同步服务包 `E6` 的气泡系统）：
  - `GET /api/v2/global-ref/catalog?category=...&q=...`：6 分类统一搜索联想；
  - `GET /api/v2/global-ref/detail?category=...&key=...`：单标的完整图表序列 + 0-LLM 玻璃箱解读 + 算式拆解 + 受影响板块提示 + 关联新闻；
  - `POST /api/v2/global-ref/snapshots`：批量返回最多 20 个气泡的**轻量实时摘要**（用于包 `E6` 气泡毫秒级渲染）。

#### 2. 前端落位与交互
- **`SideNav` 升级为 6 大一级战区**：新增 `06 外部参考`（`view='global_ref'`，青金/琥珀色标），接入 `main.tsx` 的 `<KeepAlivePane paneId="view-global-ref" />` 与分层导航历史栈（`globalRefTab` URL 参数支持前进/后退）。
- **`GlobalRefPage.tsx`**（懒分包，不膨胀 `index-*.js`）：顶部 6 分类 `FluidTabs` + 内部 `<KeepAlivePane>` 保活；每项卡片右侧/下方带玻璃箱规则解读、可能影响的板块/产业链标签、近端新闻佐证以及受确认门禁保护的「按需生成 AI 专题点评」按钮。

#### 3. 验收门禁
- 离线单测：6 分类查询、0-LLM 规则解读透出触发条件、`/ai-brief` 无 `confirm_paid_llm=true` 返回 `403`、`13F` 45 天滞后标注、制裁清单原文完整透出；前端构建 `index-*.js < 500 KB`、`0 ': any'`。

---

### 包 `E6`（模块 E 下）：4 类研究主体「个人研究备注 + 外部影响源气泡区」闭环

#### 1. 通用组件设计（一次开发、全站 4 处复用）
- **`<ResearchNoteAndSignalsCard subjectType={...} subjectKey={...} subjectTitle={...} />`**：
  - **个人研判备注区**：支持 Markdown 编写、手动保存/防抖提示、更新时间显示；
  - **外部影响源气泡栏**：
    - 「+ 增加外部影响源」按钮 → 打开轻量选择器弹窗（6 大分类 Tab + 即时搜索 `/global-ref/catalog` + 可选填写一句「传导理由」，校验必为 QDC 真实存在标的）；
    - 已挂载项渲染为**带类型色标 + 轻量实时状态摘要的气泡**（例如 `🟠 沪铜 CU · 贴水+2.1%`、`🔵 NVDA · +3.4%`、`🔴 CMIC清单`、`🟣 10Y美债TIPS · 1.85%`），悬浮显示用户自填的“传导理由”，右上角带 `×` 移除按钮；
  - **`<ExternalSignalDetailDrawer />`**：点击任意气泡，右侧滑出玻璃箱抽屉——复用 `/global-ref/detail` 展示完整走势图、**默认展开**的弱底框计算过程与规则解读、用户为该气泡写的传导理由、以及一键直达「06 外部参考」该标的完整视图的按钮（完整写入导航历史，点 `←` 秒退回原研究页面且保活不丢进度！）。

#### 2. 挂载全部 4 类研究主体
1. **领域整体**：`DomainPage` 顶部/概览区（`subjectType='domain'`, `subjectKey=selectedDomain`）；
2. **产业链节点 / 全局标准对象**：`DomainNodeDetailDrawer` & `ObjectGraphExplorerTab` 详情区（`subjectType='chain_node' | 'standard_object'`）；
3. **个股尽调**：`StockResearchView` 主研究面板（`subjectType='stock'`, `subjectKey=stockCode`）；
4. **假设账本研究项目**：`ResearchEventDrawer` / 研究项目详情面板（`subjectType='research_event'`, `subjectKey=researchEventId`）。

#### 3. Obsidian 剪贴板 & 冷备闭环
- 在上述 4 处点击已有的纯前端「复制 Obsidian 研究卡片」按钮时，自动将当前主体的「个人研判备注」与「关联外部影响源气泡列表（含实时摘要与传导理由）」一并格式化拼入 Markdown（仍保持纯剪贴板零写盘，ADR-10）。

#### 4. 验收门禁
- 离线单测：批量快照接口、4 类主体 CRUD 隔离互不串写；
- 前端构建零错、主包 `< 500 KB`；隔离实数冒烟验证气泡添加 → 实时摘要加载 → 点击抽屉 → 跳转 `06 外部参考` → 点顶栏 `←` 秒退回原页且备注保活不丢失。

---

### 包 `E7`（模块 F & 全站总收口）：高频微观结构 6 特征蒸馏 × 183 维「防换皮正交照妖镜」+ 总验收与手册同步

#### 1. 高频转低频微观结构 6 特征蒸馏（`0 LLM`）
- 新增 `v2/backend/app/quant_studio/microstructure_builder.py`：
  - 基于只读 `cn_tick`（59 GB）、`stocks_1m`（30 GB）、`stocks_5m`（8.4 GB），按年/日增量蒸馏 6 组完全可解释的日频特征至 `D:\数据\SerendipityDATAbase\quant_lake\microstructure\YYYY.parquet`（~150 MB）：
    1. `am_pm_ret_spread`（早盘 30m 收益 − 尾盘 30m 收益）
    2. `smart_vs_retail_flow`（`cn_tick` `bs=0/1` 大单≥20万净买 − 小单<4万净买 / 成交额）
    3. `rsj_intraday`（`stocks_5m` 上下行跳跃波动不对称偏度）
    4. `corr_ret_vol_1m`（`stocks_1m` 分钟收益率与成交量相关系数）
    5. `pm_amount_share`（午盘成交额占比）
    6. `avg_tick_amount_ratio`（单笔平均成交额 / 20日均值）
  - 全部注册为量化工作坊可检/可回测因子，自带精确公式与直觉描述。

#### 2. `cn_factor_daily` 183 维「防换皮正交照妖镜」
- 新增 `v2/backend/app/quant_studio/factor_orthogonality.py` + `POST /api/v2/quant/factors/orthogonality-check`：
  - 给定任意待检因子序列，通过 DuckDB 只读直读 `cn_factor_daily`（183 维传统估值/换手/技术指标），按日截面计算 Spearman Rank 相关系数均值：
    - 输出相关性绝对值最高的 **Top 5 传统因子**（附相关系数与覆盖样本数）；
    - 对 Top 3 传统因子做截面 OLS 正交剥离，输出 **「剥离前 RankIC / ICIR」vs「正交残差后 RankIC / ICIR」** 对照表（零黑箱结论，由用户一眼看穿是否为换皮旧因子）。

#### 3. 前端联动与全站总验收
- **量化工作坊 → 单因子检验**：新增「183 维防换皮正交照妖镜」玻璃箱面板（**默认展开**，弱对比度底框展示 Top 5 传统因子相关表与正交前后 IC 对比）；且在极值样本列表中，点击任意股票+日期一键跳至「盘面总控 → 行情与资金深度」该日 `1m` 分时图与分时资金流回放验算。
- **正式库幂等补表门禁 `EG1`（需用户显式批准）**：仅在所有 `E0–E7` 隔离测试与双主题真浏览器验收全部绿灯后，执行一次幂等脚本为 D 盘正式 `serendipity_app.sqlite` 补齐 `user_research_note_v1`、`user_external_signal_link_v1` 两张空表，并为 `market_cockpit.sqlite` 增量构建 `market_macro_erp_panel`（全程 `quick_check=ok`、0 修改既有表、0 `DROP TABLE`）。
- **手册同步与最终核验**：
  - 同步更新 `v2/docs/handbook/02-data-layer-and-apis.md`、`04-decisions-and-glossary.md`（记录玻璃箱宪法与外部参考解耦决议 ADR-22）、`05-status-and-gaps.md`、`06-operations-and-guardrails.md`；
  - 跑完 `pytest -m core` 全绿 + 前端 `tsc -b && vite build`（`index-*.js < 500 KB`, `0 ': any'`）+ 手册内链 `broken=0` + 隔离双库双主题真浏览器全链路验收（`0` 控制台报错、`0` 意外 HTTP ≥ 400）。

---

## 四、分包风险与兼容性护栏（执行前自检）

| 风险点 | 防护措施 |
|---|---|
| `index-*.js` 主包超 500 KB 红线 | `GlobalRefPage.tsx`、`ExternalSignalDetailDrawer.tsx` 与新增图表模块全部使用 `React.lazy` 独立分包；每包完成后检查 Vite bundle 报告 |
| `test_active_route_counts_and_sealed_isolation` 路由数断言 | 每包新增只读/本地路由后同步更新断言基线，始终确保 `sealed=0`（多 Agent `/research-lab` 0 加载） |
| 历史数据盘体量膨胀 | 仅把高频蒸馏（~150 MB）与 ETF 被动流（~80 MB）写进 `quant_lake/`；13F/制裁/关税/CCASS/183 维因子/调研解禁全部 DuckDB 零拷贝直读 |
| 披露时间滞后（未来函数） | `cn_restricted_release` 严格按 `ann_date`、`cn_holder_num` 按 `shareholder_cnt_ann_date`、`cn_top_holders` 按 `announce_date`、`13F` 强制标注 45 天滞后 |
| 误触正式库或付费 LLM | 全部测试隔离在 `_tmp/pytest-*` 并及时清理；`E5` 可选 AI 专题研判默认关闭且后端强校验 `confirm_paid_llm=true` 返回 `403` |

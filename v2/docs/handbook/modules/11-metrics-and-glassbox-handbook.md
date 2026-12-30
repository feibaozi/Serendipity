# 模块 11 · Serendipity V2 全模块数据类型、投研解读与玻璃箱计算方法手册（静态参考专册）

> **文档角色**：全站唯一权威的**指标含义、投研解读与玻璃箱计算方法手册**（静态参考，不记录动态施工流水；运行态状态统一查阅 [05-status-and-gaps.md](../05-status-and-gaps.md)）。  
> **设计宪法（[ADR-22](../04-decisions-and-glossary.md)）**：Serendipity 定位为**辅助投研决策终端**，拒绝一切黑箱总分与黑箱结论。所有经过加工、聚合、加权或统计推断的数据，都必须公开公式、参数、单位、空值处理与局限说明。  
> **配套专册**：关于底层数据库表名、字段名、类型与索引的精确字典，请查阅 [10-data-layer-schema-dictionary.md](10-data-layer-schema-dictionary.md)。

## 目录
0. [全局通用基础口径与四大铁律](#〇全局通用基础口径与四大铁律)
1. [01 盘面总控（市场宏观、分时深度、资金矩阵、情绪生态与板块轮动）](#一01-盘面总控)
2. [02 领域图谱（题材评分、阶段状态机、产业链瓶颈、纯度权重与 `rev=4` 边角色）](#二02-领域图谱)
3. [03 新闻情报（四桶分流、时间守卫、源解析 v4 与轻导航）](#三03-新闻情报)
4. [04 个股验证（5 域事实分、4 座富矿、筹码供给/ETF穿透/转债T+0 与假设结算）](#四04-个股验证)
5. [05 量化工作坊（PIT 底座、6 独门因子、微观结构 6 特征、183 维正交照妖镜与评估回测）](#五05-量化工作坊)
6. [06 外部参考与 4 类主体人工备注气泡（全球资产、0-LLM 规则与人工解耦）](#六06-外部参考与-4-类主体人工备注气泡)

---

## 〇、全局通用基础口径与四大铁律

在阅读任意模块数值前，先掌握贯穿全站的四条底层口径：

1. **三时间分离（[ADR-01](../04-decisions-and-glossary.md)）**：
   - **数据所属日（`trade_day` / `report_date`）**：这笔行情或财报属于哪一天/哪一期；
   - **市场可见时间（`published_at` / `notice_date` / `ann_date` / `visible_from`）**：二级市场投资者**最早合法知道**该事实的时间；所有 PIT 回测、筹码供给、财报与一致预期均强制以可见时间 $\le T$ 过滤，杜绝未来函数；
   - **系统入库/刷新时间（`created_at` / `first_seen_at`）**：仅作运维审计，**严禁冒充市场可见时间**。
2. **金额与数量单位统一**：
   - 全站所有金额字段统一为 **元（`amount_yuan`）**；全站日线成交量统一为 **股（`volume_shares`）**；
   - 原始 `cn_tick` 成交量单位为 **手**（100 股），在分笔主动资金流与 E7 微观结构蒸馏中强制执行 $\text{金额} = \text{price} \times \text{volume}_{\text{手}} \times 100$；可转债 `cn_cb_tick` 1 手 = 10 张，单笔金额强制按 $\text{price} \times \text{volume}_{\text{手}} \times 10$ 核算。
3. **复权口径统一**：
   - 日常看盘 K 线默认 **前复权（`qfq`）**（`qfq_factor = hfq_factor / latest_hfq_factor`，使末日现价与真实盘面一致且区间涨跌幅与 `hfq` 严格等价，支持瞬时切换 `hfq` / `raw`）；**全站收益率（5D/20D/60D）、研究假设 T+5/10/20 结算、投资检验与量化回测全部采用后复权 `hfq_close = close × hfq_factor`**，确保跨分红送转连续可比。
4. **局部缺失不补零（[ADR-02](../04-decisions-and-glossary.md)）与文本零污染（[ADR-05](../04-decisions-and-glossary.md)）**：
   - 单股或单日缺数保持 `NULL` 并标注 `partial`，绝不静默填 0 伪造均值或分母；
   - 文本轻导航、卖方研报、个股富矿、筹码供给、ETF 被动流与外部参考信号**均显式标 `formal_score_impact=False`**，与客观规则评分并列展示、绝不互相加减污染。

---

## 一、01 盘面总控

> **前端入口**：`/?view=workspace`（4 子视图：今日驾驶舱 / 行情与资金深度 / 资金矩阵与大盘结构 / 市场情绪与涨停生态 + 板块发现雷达）

### 1.1 市场环境五维评分（`market_regime_rule_score_v1`）
- **① 数据源与原始口径**：只读 `qdc_market.sqlite`（`stock_daily`、`index_daily`、`stock_limit_status`），0 LLM。
- **② 精确公式与步骤**：
  $$\text{TotalScore} = 0.30 S_{\text{breadth}} + 0.20 S_{\text{liquidity}} + 0.20 S_{\text{risk}} + 0.15 S_{\text{trend}} + 0.15 S_{\text{sentiment}}$$
  - 每个子维度先线性映射至 $[0, 100]$：$\text{RangeScore}(x; L, H) = \text{clip}\!\left(\frac{x - L}{H - L} \times 100,\; 0,\; 100\right)$；
  - 例如 `market_breadth` 取上涨家数占比 $\frac{N_{\text{up}}}{N_{\text{up}}+N_{\text{down}}}$（映射区间 $[0.25, 0.75]$）与涨停占比 $\frac{N_{\text{limit\_up}}}{N_{\text{limit\_up}}+N_{\text{limit\_down}}}$（映射区间 $[0.20, 0.80]$）的等权均值；
  - 若某一维度缺失（如流动性分位不足 5 日历史），按有效维度权重**重新归一化**并标 `partial`。
- **③ 投研含义与解读**：
  - `≥ 70`：强势多头扩张期（赚钱效应扩散，适合主线进攻）；
  - `45–70`：结构性震荡期（指数无趋势，需聚焦高纯度主线或轮动）；
  - `< 45`：弱势防御期（宽基走弱+炸板抬头，需控制仓位与回撤）；
  - **与因果 HMM 双印证**：驾驶舱并列展示量化侧**因果前向滤波 HMM** 隐状态概率 $P(S_t \mid x_{1:t})$（绝不使用含未来信息的 Viterbi/Smoother）。规则分高但 HMM 风险概率抬头时，往往提示结构分化或拐点预警。
- **④ 局限与防误读红线**：属于当日/近期截面温度计，**不预测明日涨跌**；历史样本窄窗时 HMM 会挂 ADR-19 短样本提示。
- **⑤ 源码位置**：[market_environment.py](../../../backend/app/scoring/market_environment.py) · [regime_hmm.py](../../../backend/app/quant_studio/regime_hmm.py)

### 1.2 宏观股债定价锚（`E1` · 沪深 300 ERP × 利率/信用/中美利差 × 政策气候）
- **① 数据源与原始口径**：`market_cockpit.sqlite:market_macro_erp_panel`（由 `D:\数据\QDCData` 的 `cn_index_cons`、`cn_valuation_1d`、`cn_rate_cn`、`cn_fx_1d`、`imai_macro` 增量同步，覆盖 2016–2026 共 `2,797` 交易日）。
- **② 精确公式与步骤**：
  1. **沪深 300 市值加权盈利收益率**：按当日有效成分股（`hs300_member_count`）以总市值加权求得整体 `hs300_pe_ttm`，盈利收益率 $E/P = \frac{100}{\text{PE}_{\text{TTM}}}$（%）；
  2. **股债风险溢价（ERP）**：
     $$\text{ERP}_t = \frac{100}{\text{hs300\_pe\_ttm}_t} - y_{\text{CN10Y}, t}$$
  3. **滚动历史分位（5Y / 10Y）**：在截至 $t$ 日过去 5 年（1,260 日）/ 10 年（2,520 日）的因果窗口内计算 $\text{ERP}_t$ 的百分位排名（0–100%，**严格不看未来**）；
  4. **配套宏观利差**：
     - 股息率利差：$\text{DivSpread}_t = \text{hs300\_dv\_ttm}_t - y_{\text{CN10Y}, t}$（%）；
     - 期限利差：$(y_{\text{CN10Y}} - y_{\text{CN1Y}}) \times 100$（bp）；信用利差：$(y_{\text{AAA10Y}} - y_{\text{CN10Y}}) \times 100$（bp）；
     - 中美 10Y 利差：$(y_{\text{CN10Y}} - y_{\text{US10Y}}) \times 100$（bp）；美国 10Y 盈亏平衡通胀预期：$y_{\text{US10Y}} - y_{\text{US10Y\_Real}}$（%）。
  - **真实数值代入算例（正式库 `2026-12-22`）**：
    - `hs300_pe_ttm = 12.5267`（275 只有效成分）$\Rightarrow$ 盈利收益率 $= 100 / 12.5267 = \mathbf{7.9829\%}$；
    - `cn_10y_yield = 1.5207%` $\Rightarrow$ $\text{ERP} = 7.9829\% - 1.5207\% = \mathbf{6.4622\%}$；
    - 10 年因果分位 $= \mathbf{78.97\%}$，5 年分位 $= \mathbf{59.47\%}$；股息率利差 $= 3.0028\% - 1.5207\% = +1.4821\%$；中美 10Y 利差 $= (1.5207 - 5.02) \times 100 = \mathbf{-349.93\text{ bp}}$。
- **③ 投研含义与解读**：
  - **高 ERP 分位（如 $> 75\%$）**：权益相对无风险国债的赔率具显著吸引力（估值安全垫厚），但高赔率不等于立刻上涨，需结合政策气候（`monetary_cnt_20d_ma`）与流动性拐点观察；
  - **低 ERP 分位（如 $< 20\%$）**：股债性价比偏低，权益估值透支或利率快速上行压制估值；
  - **信用利差走阔 + 中美倒挂加深**：提示信用风险溢价抬升与外资流出约束。
- **④ 局限与防误读红线**：ERP 衡量的是**中长期估值赔率锚**而非短线择时器；PE(TTM) 含周期股盈利波动，盈利下行期需警惕“低 PE 价值陷阱”。
- **⑤ 源码位置**：[macro_erp.py](../../../backend/app/market_cockpit/macro_erp.py) · [MacroErpAnchorCard.tsx](../../../frontend/src/features/workspace/MacroErpAnchorCard.tsx)

### 1.3 分时技术指标（MACD / KDJ / RSI / BOLL）与分笔主动资金流
- **① 数据源与原始口径**：DuckDB 直读 `QDCData/{stocks_1m,stocks_5m,cn_index_15m..,cn_etf_15m..,cn_tick,cn_etf_tick}`；支持指数、ETF 与 A 股个股（含从量化工作坊极值样本一键跳转）。
- **② 精确公式与步骤**：
  - **分时 MACD(12, 26, 9)**：$\text{DIF} = \text{EMA}_{12}(C) - \text{EMA}_{26}(C)$，$\text{DEA} = \text{EMA}_9(\text{DIF})$，$\text{HIST} = 2(\text{DIF} - \text{DEA})$；
  - **分时 KDJ(9, 3, 3)**：$\text{RSV}_t = \frac{C_t - L_9}{H_9 - L_9} \times 100$，$K_t = \frac{2}{3}K_{t-1} + \frac{1}{3}\text{RSV}_t$，$D_t = \frac{2}{3}D_{t-1} + \frac{1}{3}K_t$，$J_t = 3K_t - 2D_t$；
  - **分时 RSI(14)**：Wilder 平滑涨幅均值与跌幅均值比；**BOLL(20, 2)**：$\text{MA}_{20} \pm 2\sigma_{20}$；
  - **分笔主动资金流（`cn_tick`）**：
    - 强制剔除 `bs = 8`（无量集合撮合）并隔离 `bs = 2`（集合竞价）；
    - `bs = 0` 为主动买入（外盘），`bs = 1` 为主动卖出（内盘）；每笔成交额 $= \text{price} \times \text{volume}_{\text{手}} \times 100$；
    - 按单笔金额分档统计超大单（$\ge 100$ 万）、大单（$[20, 100)$ 万）、中单（$[4, 20)$ 万）、小单（$< 4$ 万）的分时累计净主动买入曲线。
- **③ 投研含义与解读**：股价创日内新高但分笔大单净买走平或回落（**量价/资金顶背离**）提示冲高派发；分时急跌但大单逆势净流入提示承接吸筹。
- **④ 局限与防误读红线**：A 股拆单算法会将大资金拆为多笔中小单，故分笔档位反映的是**显性主动攻击意愿**，并非完整机构持仓成本。
- **⑤ 源码位置**：[queries.py](../../../backend/app/market_cockpit/queries.py) · [MarketTerminalView.tsx](../../../frontend/src/features/workspace/MarketTerminalView.tsx)

### 1.4 东财人气拥挤度四象限（`E4`）与东财 1,094 板块轮动
- **① 数据源与原始口径**：`QDCData/cn_theme_heat` + `cn_mainflow_1d` + `cn_chips`（人气覆盖起点约 2026 年中）；板块轮动直读 `qdc_market.sqlite` 东财 1,094 板块。
- **② 精确公式与步骤**：
  - **四象限客观坐标（绝无黑箱情绪分）**：
    - 横轴 X：人气排名跃升幅度（`rank_change`，排名越靠前提升越大越靠右）；
    - 纵轴 Y：主力资金净流入占比（`main_net_inflow_ratio`，%）；
    - 气泡颜色/大小：获利盘比例（`winner_rate`）与成交额。
  - **板块轮动超额与动态轨迹**：$\text{Excess}_{b, k} = R_{b, k} - R_{\text{HS300}, k}$（$k \in \{1\text{D}, 5\text{D}, 10\text{D}, 20\text{D}\}$），并统计观测成员上涨扩散度 $\frac{N_{\text{up, obs}}}{N_{\text{obs}}}$；动态轮动面板（`/qdc-sector-rotation/dynamics`）基于相对强弱截面的 **JdK-style Z-Score RRG（`RS-Ratio` × `RS-Momentum`）** 刻画板块在 `领涨 Leading / 转弱 Weakening / 落后 Lagging / 改善 Improving` 四象限的轨迹演进，并按日计算全池板块排名的 **Spearman 轮动速度（$1 - \rho_{\text{Spearman}}$）** 与 **Top 5 成交额拥挤度**（自动剔除融券/陆股通/指数成分等元标签板块，支持行业/全部/概念切换）。
  - **行情深度多指数/ETF 原地叠加（`C5`）**：`MarketTerminalView` 通过 `TerminalOverlayControls` 复用统一多标的对比后端（`POST /api/v2/stocks/compare`），支持「同起点涨跌幅 % / 相对主标的超额 % / 动态回撤 %」与「主标的 K 线 + 右轴叠加对比折线」双模式，覆盖 `1d/1w/1M` 及单日 `1m/5m` 分时叠加。
- **③ 投研含义与解读**：
  - **右上象限（人气升 + 主力进）**：真主线共振加速；
  - **右下象限（人气爆 + 主力出）**：高拥挤度派发陷阱（散户接盘预警）；
  - **左上象限（人气冷 + 主力潜伏）**：左侧资金提前布局区（赔率最佳的跟踪池）。
- **④ 局限与防误读红线**：东财板块历史完整分母未知，按 **ADR-02** 固定 `expected_member_count = NULL`、`member_ranking_ready = False`，仅做已观测成员统计，绝不伪造全体分母排名。
- **⑤ 源码位置**：[heat_and_cb.py](../../../backend/app/stock_research/heat_and_cb.py) · [sector_rotation.py](../../../backend/app/platform_data/queries/sector_rotation.py)

---

## 二、02 领域图谱

> **前端入口**：`/?view=domain`（模式 A 三 Tab：领域作战图 / 全局对象百科 / 领域配置与编辑）

### 2.1 产业链节点纯度权重（`stock_weights`）与加权实时热力
- **① 数据源与原始口径**：领域链配置 `config/chains/<domain_id>.json` 中的 `stock_weights` + `qdc_market.sqlite` 个股日线/主力资金。
- **② 精确公式与步骤**：
  - 节点 $u$ 下每只映射股 $i$ 具备显式纯度权重 $w_{u,i} \in (0, 1]$（缺省回落 $1.0$）：
    - **核心 Core**：$w \ge 0.8$；**兼营 Secondary**：$0.5 \le w < 0.8$；**概念 Concept**：$w < 0.5$；
  - 节点纯度加权涨跌幅与主力净流：
    $$R_{u, t}^{\text{weighted}} = \frac{\sum_{i \in u} w_{u,i} \cdot r_{i,t}}{\sum_{i \in u} w_{u,i}}$$
- **③ 投研含义与解读**：对比「等权热力 vs 纯度加权热力」：若等权大涨但纯度加权滞涨，说明是边缘题材小票炒作而非核心产业链景气兑现；反之则是龙头核心共振。
- **④ 局限与防误读红线**：`stock_weights` 属于研究配置的业务纯度估计（非财报精准分部营收占比），需随公司业务变化在树形编辑器中定期校准。
- **⑤ 源码位置**：[catalog.py](../../../backend/app/domains/catalog.py) · [qdc_snapshot_refresh.py](../../../backend/app/themes/qdc_snapshot_refresh.py)

### 2.2 题材主线动态分（`theme_mainline_dynamic_v3`）、阶段状态机与瓶颈评分
- **① 数据源与原始口径**：`qdc_snapshot_refresh.py`（0 LLM，`universe_snapshot_id="qdc_native_all_a"`）读取 `qdc_market.sqlite` 并落盘 `theme_score_snapshot_v2`、`theme_stage_snapshot_v2`、`chain_opportunity_snapshot_v2`。
- **② 精确公式与步骤**：
  - **瓶颈评分 `compute_bottleneck_score`**：综合 `supply_gap_pct`（供需缺口）、`expansion_cycle_months`（扩产周期）、`price_change_6m`（近 6 月涨价幅度）、`domestic_substitution_rate`（国产替代空间）与 `supplier_concentration`（CR 集中度）映射至 $[40, 90]$ 区间加权合成；
  - **题材主线动态分**：将产业逻辑/瓶颈分与市场确认三要素（个股事实分中位数 `stock_score_quality`、20D 动量宽度 `stock_momentum_breadth`、主力资金得分 `stock_capital_flow`）按 `scoring_overrides_v2` 权重（可按领域定制）合成；
  - **阶段状态机**：基于主线分水平、近 5 日斜率与扩散宽度判定 `warmup`（不足 7 日历日）/ `萌芽` / `主升` / `分歧` / `退潮`。
- **③ 投研含义与解读**：高瓶颈分 + 低市场确认 = 产业逻辑硬但尚未启动（左侧潜伏）；高瓶颈分 + 高市场确认 = 景气与资金共振主升浪；低瓶颈分 + 高市场确认 = 纯主题情绪博弈。
- **④ 局限与防误读红线**：供给侧参数若标注 `evidence_status="proxy"` 表示行业近似代理值，应优先核对一手产销与涨价数据。
- **⑤ 源码位置**：[service.py](../../../backend/app/themes/service.py) · [stages.py](../../../backend/app/themes/stages.py) · [opportunities.py](../../../backend/app/themes/opportunities.py)

### 2.3 全局标准对象图谱 `rev=4+` 结构化边角色与量化扩散矩阵
- **① 数据源与原始口径**：`matching_network_snapshot_v2`（跨领域共享标准对象与有向业务边）。
- **② 精确公式与步骤**：每条有向边 $A \to B$ 具备三元语义：
  - `role_type`：`demand_pull`（需求拉动）、`cost_input`（成本传导）、`substitute`（技术/产品替代）、`bottleneck`（产能/技术卡点）、`company_exposure`（公司业务暴露）；
  - `polarity`：$+1$（正向利好传导）/ $-1$（负向挤压或替代）；`lag`（传导时滞估计）；
  - 只读接口 `GET /api/v2/object-graph/diffusion-matrix` 将有向边投影为带符号稀疏邻接矩阵供量化工作坊单向消费。
- **③ 投研含义与解读**：同一条上游涨价新闻，沿 `demand_pull/+1` 利好上游设备商，沿 `cost_input/-1` 压制下游无议价权整机厂——避免“见概念一刀切”。
- **④ 局限与防误读红线**：边角色由人工/受控 LLM 基于公开业务资料推断，不代表固定弹性系数，具体传导强度受当期供需格局影响。
- **⑤ 源码位置**：[relations.py](../../../backend/app/object_graph/relations.py) · [edge_enrichment.py](../../../backend/app/object_graph/edge_enrichment.py)

---

## 三、03 新闻情报

> **前端入口**：`/?view=news`

### 3.1 QDC 0-LLM 四桶收件箱与盘中/盘后时间守卫（[ADR-14](../04-decisions-and-glossary.md)）
- **① 数据源与原始口径**：`QDCData/imai_news` + `imai_infolayer/news_security_link_scored` + `qdc_market.sqlite:instrument_identity`。
- **② 精确规则**：
  - **0-LLM 硬清洗四桶分流**：
    1. `direct`（直击个股/领域持仓标的，精确命中代码或简称）；
    2. `graph`（命中全局标准对象图谱高相关词法/向量）；
    3. `macro`（命中宏观政策/利率/海外宏观共享驱动）；
    4. `rest`（低相关长尾，不消耗模型）；另有 `failed` 失败重试队列。
  - **双分支时间守卫**：
    - 仅当 `publish_precision == 'second'` 且带明确时区时置 `intraday_usable = True`；
    - 日级或未知时区新闻强制 `published_at = NULL, intraday_usable = False`：**严格盘中模式（`intraday_strict=True`）硬阻断**；**盘后研究模式（`mode="eod_research"`）允许放行并显式标记盘后口径**。
- **③ 投研含义与解读**：先用 0 费用四桶筛掉 80%+ 噪音，再按需手动勾选 1–50 篇重磅新闻触发轻导航（首次成功永久冻结，二次查看 0 调用）。
- **④ 局限与防误读红线**：轻导航只输出**方向、传导路径、成立条件与原文出处**，`formal_score_adjustment = False`，绝不加减个股或题材量化分。
- **⑤ 源码位置**：[qdc_triage.py](../../../backend/app/news_policy/qdc_triage.py) · [news_import.py](../../../backend/app/platform_data/news_import.py)

---

## 四、04 个股验证

> **前端入口**：`/?view=stock`（4 Tab：个股尽调 / 多标的对比 / 假设账本 / 投资检验）

### 4.1 QDC 5 域原生个股事实分（`stock_fact_rule_v3`）
- **① 数据源与原始口径**：只读 `qdc_market.sqlite` 5 域（量价复权与元成交额、估值、主力资金、当前财务摘要 `current_revision`、真实 ST/停牌/涨跌停风险），0 LLM。
- **② 精确公式与步骤**：
  - 四大基础计分维度基准权重：
    - `price_liquidity`（量价趋势与元流动性）：**0.30**；
    - `valuation`（PE/PB/股息率相对水位）：**0.25**；
    - `mainflow`（当日及近 5 日主力净流占比）：**0.20**；
    - `financial_current`（ROE/毛利率/营收同比/净利同比/负债率）：**0.25**；
    - 第 5 域 `risk_tradability`（ST/停牌/连续跌停）作风险扣减与红牌提示（命中财务硬边界时 `total_score = NULL, action_label = "excluded"`）。
  - **ADR-02 局部缺失重归一化**：若某股缺失财务维度（如次新股或银行特殊科目），有效总权重 $W_{\text{eff}} = 0.30 + 0.25 + 0.20 = 0.75$，则归一化权重变为 $w'_k = w_k / W_{\text{eff}}$，绝不填 0 冤枉扣分。
  - **评级档位**：`A`（$\ge 75$）、`B`（$60\text{–}75$）、`C`（$45\text{–}60$）、`D`（$< 45$）。
  - **简明算例**：若某股 `price_liquidity=82`、`valuation=68`、`mainflow=74`、`financial_current=NULL`（缺数），则总分 $= \frac{0.30\times 82 + 0.25\times 68 + 0.20\times 74}{0.75} = \frac{56.4}{0.75} = \mathbf{75.20}$（评级 `A`，状态标 `partial` 提示缺失财务维度）。
- **③ 投研含义与解读**：用于快速做横向体检与风险排雷，而不是“高分就买”。高分但处于高位缩量时，需结合下方筹码供给与 ETF 资金流交叉印证。
- **④ 局限与防误读红线**：估值与财务采用 `current_revision`（最新修订版）而非历史公告日 PIT 版，严禁将历史页面截图直接当作无未来函数回测依据（严格 PIT 检验请去 `05 量化工作坊`）。
- **⑤ 源码位置**：[stock_fact_v3.py](../../../backend/app/scoring/stock_fact_v3.py)

### 4.2 筹码供给与机构暗线（`E2` · 玻璃箱默认展开）
- **① 数据源与原始口径**：DuckDB 零拷贝直读 `QDCData/{cn_restricted_release,cn_block_trade,cn_holder_num,cn_top_holders,cn_equity_events,cn_governance,cn_fund_holdings}`。
- **② 精确 PIT 过滤与计算规则**：
  - 限售解禁排雷：`ann_date <= as_of AND float_date > as_of`，计算未来 90 日解禁股数占自由流通股本比；
  - 大宗交易折溢价率：$\text{DiscountPct} = \frac{\text{block\_price} - \text{close}}{\text{close}} \times 100\%$（区分机构专用席位接盘 vs 营业部折价减持）；
  - 股东户数变化率：按 `shareholder_cnt_ann_date <= as_of` 计算环比变化（户数减少 = 筹码趋向集中）；
  - 增减持/回购/机构调研/券商月度金股：全部按披露日/调研日 $\le \text{as\_of}$ 严格截断，`formal_score_impact = False`。
- **③ 投研含义与解读**：大额解禁临近 + 大宗持续高折价减持 = 强供给压制（警惕拉高派发）；户数连续下降 + 密集机构调研 + 回购落地 = 筹码锁仓与机构暗线共振。
- **④ 局限与防误读红线**：十大流通股东与公募持仓存在**季报披露滞后（最长 1–2 个月）**，玻璃箱已显式标注报告期与公告日。
- **⑤ 源码位置**：[chip_and_inst.py](../../../backend/app/stock_research/chip_and_inst.py) · [StockChipAndInstPanel.tsx](../../../frontend/src/features/research/StockChipAndInstPanel.tsx)

### 4.3 ETF 每日 PCF 被动资金穿透（`E3` · 玻璃箱默认展开）
- **① 数据源与原始口径**：`QDCData/{imai_etf,cn_etf_pcf,cn_etf_adj/split_events,cn_daily_full,cn_valuation_1d}`（落盘 `quant_lake/etf_passive_flow/YYYY.parquet`）。
- **② 精确公式与步骤**：
  1. **剔除拆分/合并干扰日**：查询 `cn_etf_adj/split_events`，在除权日与份额变动日剔除对应 ETF，防止份额拆分被误算为巨额净申购；
  2. **计算 ETF 净申赎篮子数（Creation Units）**：
     $$\Delta \text{CU}_{e, t} = \frac{\text{Shares}_{e, t} - \text{Shares}_{e, t-1}}{\text{creation\_redemption\_unit}_{e, t}}$$
  3. **穿透 PCF 成分股篮子**（剔除必须现金替代项 `substitution_flag = '2'`）：
     $$\Delta Q_{e \to i, t} = \Delta \text{CU}_{e, t} \times \text{quantity}_{e, i, t}, \qquad \text{Flow}_{e \to i, t} = \Delta Q_{e \to i, t} \times \text{close}_{i, t}$$
  4. **按个股汇总**：拆分为宽基 ETF 被动流（`broad_etf_flow_yuan`，如 300/500/1000/科创50）与行业/主题 ETF 被动流（`sector_etf_flow_yuan`），并计算占当日成交额比 `passive_turnover_ratio` 与 5D/20D 因果滚动和。
  - **简明算例**：若某沪深 300 ETF 当日份额净增 $9{,}000\text{ 万份}$，最小申赎单位为 $90\text{ 万份/篮子}$，则 $\Delta \text{CU} = +100$ 个篮子；若该篮子含某权重股 $200\text{ 股/篮子}$、当日收盘价 $1{,}500\text{ 元}$，则该 ETF 单日对该股的隐含被动买盘 $= 100 \times 200 \times 1{,}500 = \mathbf{+3{,}000\text{ 万元}}$；全市场 90+ 只挂钩 ETF 加总即得个股当日总被动资金流。
- **③ 投研含义与解读**：宽基 ETF 连续大额净流入往往代表险资/汇金/配置盘托底；行业 ETF 净流入急增但正股滞涨提示赛道被动资金涌入；高占比被动买盘股在指数调样或申赎反转时流动性冲击显著。
- **④ 局限与防误读红线**：PCF 属于收盘后的**估算被动配置量**（并非盘中交易所逐笔委托标签）；实物申赎中若客户以现券换购份额，二级市场实际新增买盘会低于估算上限。
- **⑤ 源码位置**：[etf_passive_flow.py](../../../backend/app/quant_studio/etf_passive_flow.py) · [StockEtfPassiveFlowPanel.tsx](../../../frontend/src/features/research/StockEtfPassiveFlowPanel.tsx)

### 4.4 逻辑热词、筹码胜率与存续可转债 `1m` T+0 领先滞后（`E4`）
- **① 数据源与原始口径**：`QDCData/{cn_theme_heat,cn_chips,stocks_1m,cn_cb_1m,cn_cb_tick}`（统一上海时区 `UTC+8` 对齐）。
- **② 精确公式与步骤**：
  - 展示个股最新人气排名、逻辑热词标签与 `cyq_perf` 获利盘比例（自动回退至最近有效日）；
  - 若存在存续可转债（如 `600745` $\to$ `闻泰转债 110081.XSHG`），自动回退至 `cn_cb_1m` 最近可用交易日，逐分钟对齐正股与转债的日内相对涨跌幅曲线 $r^{\text{stock}}_m = \frac{P_m}{P_0}-1$ 与 $r^{\text{cb}}_m = \frac{B_m}{B_0}-1$，计算实时日内强弱差与可转债成交额（手 $\times 10$）。
- **③ 投研含义与解读**：可转债实行 **T+0 且无涨跌停/20% 宽幅波动**，日内游资常在正股封板或拉升前先抢筹转债；若转债放量急拉而正股尚未跟进，提示短线资金先行试探；若正股封板但转债明显回落，提示封板承接松动。
- **④ 局限与防误读红线**：深度债性（高转股溢价率 $> 60\%$）的可转债与正股联动极弱，解读前须先核对转股溢价率。
- **⑤ 源码位置**：[heat_and_cb.py](../../../backend/app/stock_research/heat_and_cb.py) · [StockHeatAndCbPanel.tsx](../../../frontend/src/features/research/StockHeatAndCbPanel.tsx)

### 4.5 研究假设账本结算与投资检验（主观组合情景验算 + 假设 `T+5/20/60` 复盘）
- **① 数据源与原始口径**：`research_event_v2` / `research_basket_v2` / `research_basket_return_v2` + 只读 `qdc_market.sqlite`（`stock_daily` + `stock_adj_factor` + `stock_valuation_daily` + `index_daily`）。
- **② 精确公式**：
  - **假设账本结算与复盘**：以建档日 $t_0$ 与持有期 $h \in \{5, 10, 20\}$（台账结算）或 $h \in \{5, 20, 60\}$（`GET /api/v2/backtests/hypothesis-review` 只读兑现复盘）交易日的后复权收盘价计算个股收益 $R_{i,h} = \frac{P^{\text{hfq}}_{i, t_0+h}}{P^{\text{hfq}}_{i, t_0}} - 1$，组合收益 $\bar{R}_h = \sum w_i R_{i,h}$，超额收益 $\text{Excess}_h = \bar{R}_h - R_{\text{bench}, h}$（默认基准 `000300.XSHG`），未满期按 ADR-02 优雅返回 `None` 绝不补 0；
  - **主观组合情景验算**：支持等权（`equal`）、建仓日流通市值加权（`market_cap`，缺数按 ADR-02 回退等权）与自定义权重（`custom`，自动归一化至 $\sum w_i = 1$），输出单票收益贡献 $\text{Contrib}_i = w_i \cdot R_i$、单票相对基准超额与区间最大回撤，以及 `buy_and_hold` / `weekly` / `monthly` 真实涨跌停/ST/停牌订单拦截。
- **③ 投研含义与解读**：专门检验“当时真实记下来的主观研究想法与自定义仓位”，把组合胜败拆解到具体功臣/拖累个股，区分“选股真 Alpha”与“碰巧大盘普涨”。
- **④ 局限与防误读红线**：投资检验为主观研究级组合复盘器，不含真实盘口排队撮合；严禁拿今日调整后的篮子冒充历史建档。
- **⑤ 源码位置**：[service.py](../../../backend/app/research/service.py) · [static_executor.py](../../../backend/app/backtests/static_executor.py) · [hypothesis_review.py](../../../backend/app/backtests/hypothesis_review.py)

### 4.6 通用多标的自由对比引擎（`C1–C5` · 无上限混排 & 7 大按需指标池）
- **① 数据源与原始口径**：只读 `qdc_market.sqlite` + DuckDB 批量只读 `D:\数据\QDCData`（`cn_etf_1d`、`cn_margin`、`cn_etf_pcf` + `imai_etf`、`cn_fin_statements`、`cn_valuation_1d`、筹码/机构/人气/新闻与 `1m/5m` 分时）+ `market_cockpit.sqlite`（宏观参考锚），`writes_performed = False`、`llm_calls = 0`。
- **② 精确公式与口径**：
  - **统一对齐与多线型**：支持任意数量（`≥ 1`）A 股 / 指数 / ETF 混排与 `1d/1w/1M/1m/5m` 全周期（含自定义起止日），对齐交并轴后计算：
    - 累计涨跌幅 $r_{i,t} = \left(\frac{P_{i,t}}{P_{i,0}} - 1\right) \times 100\%$ 与归一化净值 $\text{NAV}_{i,t} = 100 \times \frac{P_{i,t}}{P_{i,0}}$；
    - 相对任意基准超额 $\text{Alpha}_{i,t} = r_{i,t} - r_{\text{bench}, t}$（基准可选任意宽基指数或当前列表中的任意龙头股实现 Pair Relative Strength）；
    - 区间动态回撤 $\text{DD}_{i,t} = \left(\frac{P_{i,t}}{\max_{s \le t} P_{i,s}} - 1\right) \times 100\%$；
    - 收益率相关性热力矩阵：基于对齐日收益率序列计算标的间皮尔逊相关系数 $\rho_{ij} \in [-1, 1]$。
  - **7 大按需指标与智能分流**：仅在用户 `metrics` 显式勾选时单次批量扫描对应数据源（未勾 0 扫描）：`timeseries` 自动分配至共 X 轴同步十字光标的联动副图栈（支持单指标一键叠入主图右轴），`snapshot` 自动并入可排序矩阵表（`> 6` 只自动转置为「标的为行 × 指标为列」），`macro_anchor` 叠加为全市场参考虚线；当 `quant_lake/etf_passive_flow/` 未物化时，自动零拷贝回退至 `cn_etf_pcf + imai_etf` 实时批量穿透（乘以不复权收盘价并剔除除权拆分日与 `substitution_flag = '2'`）。
- **③ 局限与防误读红线**：个股与指数/ETF 混排时严格遵守 **ADR-02**，指数/ETF 对 PE/ROE/个股主力/解禁/调研等个股专属字段一律返回 `NULL`（前端显示 `—`）绝不填 0；筹码解禁、户数、机构调研与财报 `ocf_to_netprofit` 均严格按公告日/披露日 $\le \text{as\_of}$ 截断（ADR-01）。
- **④ 源码位置**：[universal_compare.py](../../../backend/app/stock_research/universal_compare.py) · [StockCompareWorkbench.tsx](../../../frontend/src/features/research/StockCompareWorkbench.tsx) · [TerminalOverlayControls.tsx](../../../frontend/src/features/workspace/TerminalOverlayControls.tsx)

### 4.7 专业看盘前复权（`qfq`）、区间测距资金穿透与投研叠层（`V1–V7`）
- **① 数据源与原始口径**：只读 `qdc_market.sqlite`（`stock_adj_factor`、`stock_mainflow_daily`、`stock_valuation_daily`、`stock_financial_current`）+ DuckDB 只读 `QDCData`（`cn_valuation_1d`、`cn_restricted_release`、`cn_governance/stk_surv`、`cn_block_trade`）+ 只读 `serendipity_app.sqlite`（`user_research_note_v1`、`research_event_v2`、`research_basket_return_v2`），`writes_performed = False`、`llm_calls = 0`。
- **② 精确公式与口径**：
  - **无损前复权（`qfq`）**：$f^{\text{qfq}}_t = \frac{f^{\text{hfq}}_t}{f^{\text{hfq}}_{T}}$，$P^{\text{qfq}}_t = P^{\text{raw}}_t \times f^{\text{qfq}}_t$，确保末日价格 $P^{\text{qfq}}_T \equiv P^{\text{raw}}_T$ 且任意区间涨跌幅与 `hfq` 严格一致；指数/ETF 保持 $f^{\text{hfq}}_t = 1.0$；
  - **区间测距资金穿透（`Shift + 拖拽`）**：在选中区间 $[t_1, t_2]$ 内确定性汇总交易日数、区间涨跌幅、振幅、高低均价、累计成交额、累计换手率（$\sum \frac{\text{volume\_shares}}{\text{circulating\_shares}} \times 100\%$）、区间主力累计净流入、区间 ETF 被动累计流与筹码获利盘演变（$\text{ProfitRatio}_{t_1} \to \text{ProfitRatio}_{t_2}$）；
  - **投研叠层（`GET /api/v2/stocks/{symbol}/chart-overlays`）**：3Y PE 中枢隐含价 $= \frac{\text{close}_T}{\text{PE}_{\text{TTM}, T}} \times \text{median}(\text{PE}_{\text{TTM}, 3Y})$（仅当 $\text{PE}_{\text{TTM}} > 0$ 且样本 $\ge 5$ 时输出）；用户目标价/证伪红线仅从 `thesis_json` 提取明确数值（解析不到返 `NULL` 绝不猜测）；财报/除权/解禁/调研/大宗/个人研究假设（`T+5/10/20`）均按 ADR-01 公告日 $\le \text{as\_of}$ 截断，指数/ETF 严守 ADR-02 返空/NULL。
- **③ 局限与防误读红线**：投研叠层与个人 3 件套画线（`user_chart_drawing_v1`）均不篡改任何正式评分（ADR-05）；后端回测与假设结算仍严格使用后复权 `hfq`。
- **④ 源码位置**：[chart_overlays.py](../../../backend/app/stock_research/chart_overlays.py) · [ProMarketChart.tsx](../../../frontend/src/components/charts/pro/ProMarketChart.tsx) · [ProKlineCanvas.tsx](../../../frontend/src/components/charts/pro/ProKlineCanvas.tsx)

---

## 五、05 量化工作坊

> **前端入口**：`/?view=quant`（6 大工作台全 SVG `0 <canvas>`）

### 5.1 6 个 Serendipity 独门开箱 PIT 因子（0 LLM）
所有 6 个因子均严格遵守 **ADR-18（因果防穿越）**、**ADR-02（缺失保 NULL 不填 0）**、**ADR-05（不回写主观总分）**：

| 因子 ID | 核心数学算式（严格截至 $t$ 日） | 经济学逻辑与解读 | 源码位置 |
| :--- | :--- | :--- | :--- |
| `graph_demand_pull_diffusion_5d` | 沿 `rev=4` `demand_pull/+1` 1 跳入边，计算拉动端环节 5D 后复权收益减去本股 5D 收益，再乘本股 M2 `stock_weights` 纯度 | **下游先涨 $\to$ 上游核心股补涨**：高值代表下游已走强且本股纯度高、尚未充分补涨 | [serendipity_factors.py](../../../backend/app/quant_studio/serendipity_factors.py) |
| `graph_cost_substitute_pressure_10d` | 沿 `rev=4` `cost_input/substitute/-1` 入边，对上游原材料/替代品近 10D 涨幅取负并乘以纯度权重 | **成本/替代承压度**：值越高代表成本挤压或被替代压力越小（负向越轻） | 同上 |
| `chain_purity_mainflow_consensus_5d` | $w_{\text{purity}, i} \times \frac{\sum_{k=0}^{4} \text{main\_net\_inflow}_{i, t-k}}{\sum_{k=0}^{4} \text{amount\_yuan}_{i, t-k}}$ | **纯度×主力资金共振**：过滤杂毛概念股，锁定高纯度核心标的主力持续净流入 | 同上 |
| `earnings_surprise_credibility_pit` | $\text{forecast\_yoy\_mid}_{i, t} \times \text{avg\_fulfillment\_rate}_{i, \text{past } 4\text{q}}$（严格 `available_date <= t`） | **可信度加权业绩超预期**：惩罚“惯性画饼”公司，奖励历史预告兑现率高的真成长 | 同上 |
| `news_novelty_risk_adjusted_5d` | 对近 5 日 $X_{i,t} = \sum (\text{novel\_cnt} - 2 \times \text{risk\_cnt})$ 计算 60 日滚动 Z-Score（`intraday_usable=False`） | **新颖催化与风险惩罚**：正高值代表出现突发新颖正面信息；2 倍风险权重严惩负面暴雷 | 同上 |
| `etf_passive_flow_5d_ratio` | $\frac{\sum_{k=0}^{4} \text{passive\_flow\_yuan}_{i, t-k}}{\sum_{k=0}^{4} \text{amount\_yuan}_{i, t-k}}$（源自 `quant_lake/etf_passive_flow/`） | **ETF 5 日被动买盘占比**：度量持续指数基金被动申购对个股流动性的边际支撑 | 同上 · [etf_passive_flow.py](../../../backend/app/quant_studio/etf_passive_flow.py) |

### 5.2 高频微观结构 6 特征日频蒸馏（`E7` · `quant_lake/microstructure/YYYY.parquet`）
- **① 数据源与原始口径**：只读 `QDCData/{stocks_1m,stocks_5m,cn_tick}`；所有分钟时间戳统一使用与宿主机时区无关的 `epoch_ms(ts) + INTERVAL 8 HOURS` 对齐至上海时间 `UTC+8`；`cn_tick` 强制剔除 `bs=8` 并隔离 `bs=2`，手数 $\times 100$。
- **② 6 组精确公式与投研解读**：

| 特征列 / 因子 ID | 精确数学公式 | 缺失红线（ADR-02） | 投研含义与解读 |
| :--- | :--- | :--- | :--- |
| `am_pm_ret_spread` (`micro_am_pm_ret_spread`) | $\left(\frac{C_{10:00}}{O_{09:30}} - 1\right) - \left(\frac{C_{15:00}}{O_{14:30}} - 1\right)$ | 任一时段无有效 K 线留 `NULL` | 刻画早盘隔夜信息消化 vs 尾盘博弈强弱差；持续为正说明资金偏好早盘抢定价权 |
| `smart_vs_retail_flow` (`micro_smart_vs_retail_flow`) | $\frac{(\text{大单主买} - \text{大单主卖}) - (\text{小单主买} - \text{小单主卖})}{\text{连续竞价总成交额}}$（大单 $\ge 20$ 万、小单 $< 4$ 万） | 连续竞价成交额 $\le 0$ 留 `NULL` | 机构大单与散户小单日内主动方向的净背离：显著为正 = 机构吸筹、散户交筹 |
| `rsj_intraday` (`micro_rsj_intraday`) | $\frac{\sum r_j^2 \mathbb{I}(r_j > 0) - \sum r_j^2 \mathbb{I}(r_j < 0)}{\sum r_j^2}$（$r_j$ 为 5m 收益率） | 实现方差 $=0$ 或有效 bar $<8$ 留 `NULL` | Bollerslev 上下行跳跃波动偏度：极端正值常对应脉冲急拉后的次日均值回归压力 |
| `corr_ret_vol_1m` (`micro_corr_ret_vol_1m`) | $\text{Corr}_t(r_{1\text{m}}, V_{1\text{m}})$ | 有效分钟数 $<15$ 或方差 $=0$ 留 `NULL` | 1 分钟量价相关性：显著为正 = 放量脉冲拉升；显著为负 = 缩量温和上行或放量滞涨 |
| `pm_amount_share` (`micro_pm_amount_share`) | $\frac{\sum_{\text{HH:MM}\ge 13:00} \text{amount}_{1\text{m}}}{\sum_{\text{全天}} \text{amount}_{1\text{m}}}$ | 全天成交额 $\le 0$ 留 `NULL` | 午盘成交活跃度占比（A 股全市场中位数约 `37.8%`）；异常升高提示午后突发催化或偷袭 |
| `avg_tick_amount_ratio` (`micro_avg_tick_amount_ratio`) | $\frac{\overline{\text{TickAmt}}_{i,t}}{\frac{1}{20}\sum_{k=0}^{19}\overline{\text{TickAmt}}_{i,t-k}}$（严格因果 20 日） | 无有效分笔留 `NULL` | 单笔均额相对自身常态放大倍数：$> 1.5$ 提示大额机构单集中入场 |

- **⑤ 源码位置**：[microstructure_builder.py](../../../backend/app/quant_studio/microstructure_builder.py)

### 5.3 `cn_factor_daily` 183 维「防换皮正交照妖镜」（`E7` · 玻璃箱默认展开）
- **① 数据源与原始口径**：DuckDB 零拷贝只读直查 `QDCData/cn_factor_daily`（共 183 列，含 181 个传统估值/换手/动量/波动/技术指标列，按 `(ts_code, trade_date)` 自动去重），`writes_performed=False, llm_calls=0`。
- **② 精确算法与步骤（截面 Rank-OLS）**：
  1. **全量 181 维 Spearman 秩相关扫描**：在每个重叠交易日 $t$ 上，对待检因子 $f_t$ 与 181 个传统因子 $X_{t, j}$ 同时做截面秩变换（`scipy.stats.rankdata`）并求日度 Spearman 相关系数均值，选出 $|\bar{\rho}_j|$ 最大的 **Top 5 传统因子**；
  2. **截面 Rank-OLS 正交剥离（对 Top 3）**：将 $f_t$ 与 Top 3 传统因子均做截面秩标准化为 $\tilde{y}_t, \tilde{X}_t$（之所以采用 **Rank-OLS** 而非原始值 OLS，是因为如 $1/\text{PB}$ 与 $\text{PB}$ 属非线性单调换皮且原始值含极端离群点，Rank-OLS 才能准确捕获单调换皮关系），每日求解最小二乘残差：
     $$\hat{\beta}_t = (\tilde{X}_t^\top \tilde{X}_t)^{-1}\tilde{X}_t^\top \tilde{y}_t, \qquad \tilde{y}^{\text{resid}}_t = \tilde{y}_t - \tilde{X}_t \hat{\beta}_t, \qquad R^2_t = 1 - \frac{\|\tilde{y}^{\text{resid}}_t\|^2}{\|\tilde{y}_t - \bar{\tilde{y}}_t\|^2}$$
  3. **透明对照输出**：分别计算正交前 $\tilde{y}_t$ 与正交残差 $\tilde{y}^{\text{resid}}_t$ 相对未来收益的 `RankIC`、`RankICIR`、胜率及 `IC Retention Ratio`（绝不下黑箱评语）。
  - **真实数值代入算例（实库检验 `style_value_bp = 1/PB`）**：
    - 扫描 181 维耗时 `7.19s`，Top 1 命中传统因子 `pb`（$|\rho| \approx 0.99+$）；
    - Top 3 Rank-OLS 解释方差 **$R^2 = 99.5\%$**；
    - 正交前 `RankIC = +0.0664` $\to$ 剥离 Top 3 后残差 **`RankIC = -0.0114`**——玻璃箱客观揭示其几乎完全等价于传统 `pb`，无独立增量 Alpha！
- **③ 投研含义与解读**：若剥离 Top 3 传统因子后 $R^2$ 低（如 $< 30\%$）且残差 `RankIC / ICIR` 仍稳健显著，说明发现了真正的增量 Alpha；若 $R^2 > 70\%$ 且残差 IC 塌陷归零，则属经典因子“换皮”。
- **④ 局限与防误读红线**：极值样本列表支持点击任意股票+日期一键跳至「盘面总控 → 行情与资金深度」核查当日 `1m` 分时（点 `←` 秒退回且保活检验结果）；`< 250` 日窄窗口下的 ICIR 仍受样本量波动影响。
- **⑤ 源码位置**：[factor_orthogonality.py](../../../backend/app/quant_studio/factor_orthogonality.py) · [FactorOrthogonalityGlassBoxCard.tsx](../../../frontend/src/features/quant/FactorOrthogonalityGlassBoxCard.tsx)

### 5.4 单因子检验、未来函数安检门与防过拟合审计（ADR-18 / ADR-19）
- **未来函数安检门（截断微扰测试）**：将输入面板在 $T_0$ 截断（或对 $t > T_0$ 注入随机扰动）重算 $t \le T_0$ 的因子值，若 $\max |f_{\text{full}} - f_{\text{trunc}}| > 10^{-9}$ 直接红牌拦截禁止注册；
- **单因子统计**：计算截面 Spearman `RankIC`、年化 `RankICIR`、Newey-West HAC 调整 $t$ 值（修正自相关高估显著性）、5/10 组分层净值与换手成本衰减；
- **多重检验防过拟合**：所有实验强制写入不可删 `quant_trial_ledger_v1`，配合 **DSR（Deflated Sharpe Ratio）**、**CPCV（Combinatorial Purged Cross-Validation）** 与 **PBO（过拟合概率）** 检验策略是否只是“试出来的运气”；其中 `overfit_basic.py` 采用同策略族在 `quant_trial_ledger_v1` 中历史试参夏普的**实证离散度**（下限 `0.08`，避免早期静态 `0.50` 下限对低波动稳健 Multi-Pod 组合造成假阳性惩罚），并支持 `GET /api/v2/quant/trials/{strategy_id}?run_id=` 只读动态重算当前选中运行的 DSR 而不篡改不可删账本；`overfit_cpcv.py` 同步兼容旧版仅含 `nav` 列的 `equity.parquet`（如多资产 ETF 轮动运行）；
- **A 股高保真撮合红线**：强制 T+1、100 股整手、真实涨跌停与一字板拦截、停牌顺延、除权分红送转、参与率上限、平方根市场冲击、最低 5 元佣金 + 印花税（Multi-Pod 混合盘后模拟盘对 ETF 标的自动豁免印花税并补充 ETF 20 日 ADV 拆单建议）；有效交易日 `< 250` 时强制挂 ADR-19 `short_sample_prototype` 阻断短样本 ML/DL/DFL 直上模拟盘。
- **源码位置**：[factor_auditor.py](../../../backend/app/quant_studio/factor_auditor.py) · [factor_evaluator.py](../../../backend/app/quant_studio/factor_evaluator.py) · [execution_astock.py](../../../backend/app/quant_studio/execution_astock.py) · [overfit_basic.py](../../../backend/app/quant_studio/overfit_basic.py) · [overfit_cpcv.py](../../../backend/app/quant_studio/overfit_cpcv.py)

### 5.5 0-LLM 确定性双层体检结论卡与传统基础因子换皮豁免（`QU1–QU4`）
- **① 定位与口径**：纯前端确定性规则引擎（`llm_calls = 0`、零后端写库、不篡改任何正式评分），覆盖 Tab 2（单因子 + 183 维正交）、Tab 4（回测 + 容量/受阻/试参 DSR）、Tab 5（CPCV/PBO + 参数高原 + Barra/Brinson 归因）与 Tab 6（模拟盘 Shortfall 执行偏差），每页均提供顶部红/黄/绿/灰综合结论卡（可展开完整玻璃箱阈值对照表）与 KPI 内联参考区间标尺 `<MetricBenchmarkBadge />`。
- **② 关键阈值与两项硬护栏**：
  - **传统基础/风格因子换皮豁免**：对于本身即为传统风格或基准的因子（`style_*`、`category = 'style_barra'`、`compute_mode = 'qdc_native'` 或 `source_kind = 'paid_vendor'`），与 183 维传统库高 $R^2$ 属天然归属关系，自动**豁免「疑似换皮」红牌拦截**（正交指标标示 `⚪ 参考`，仅供多因子组合排共线性），综合体检直接按预测力、稳定性、单调性与费后收益评估；换皮红牌仅作用于自研/另类增量因子；
  - **ADR-02 与 ADR-19 刚性守卫**：缺失/`null` 指标一律标灰 `缺失` 绝不填 `0` 参与判分；有效样本 `< 250` 交易日时，即使全部指标达标也强制封顶为黄色 `谨慎观察`（ADR-19 短样本原型）；模拟盘 `< 5` 个跟踪交易日默认提示温和观察。
- **⑤ 源码位置**：[quantVerdictEngine.ts](../../../frontend/src/features/quant/quantVerdictEngine.ts) · [QuantVerdictBanner.tsx](../../../frontend/src/features/quant/QuantVerdictBanner.tsx) · [QuantMetricHint.tsx](../../../frontend/src/features/quant/QuantMetricHint.tsx) · [quantPresets.ts](../../../frontend/src/features/quant/quantPresets.ts)

### 5.6 一键 6 组黄金对照、FWL 向量化中性化留存率与低相关赛马推荐（`QD1–QD4`）
- **① 定位与只读护栏**：面向 Tab 2 减少重复手动调参的只读批计算体系（`writes_performed = False`、`llm_calls = 0`、`0` 新增表），共享单次 PIT 面板读取与 6 期前向收益计算，锁定标准卫生基线（`MAD 3×` / 保留 NaN / `Z-Score` / `5 组` / 剔 ST·停牌·一字板·上市 `< 60` 日），仍完整保留手工 8 旋钮微调模式。
- **② 核心数学口径**：
  - **Frisch-Waugh-Lovell（FWL）向量化行业+市值 OLS 中性化**：按申万一级行业去均值后再对去均值后的 $\ln(\text{market\_cap})$ 做单变量截面回归取残差，与逐日 `[行业哑变量, log_mc]` 全矩阵 OLS 数学严格等价；
  - **6 组黄金对照与中性化留存率**：同步输出 `all_a_neutral`（基准）、`all_a_raw`（未中性）、`hs300_neutral`、`zz500_neutral`、`zz1000_neutral`、`all_a_rank`（5%–95% 截尾 + Rank 排序稳健组），并定义 $\text{NeutralizationRetention} = \frac{|\text{RankIC}_{\text{neutral}}|}{|\text{RankIC}_{\text{raw}}|}$（$\ge 60\%$ 稳健、$< 35\%$ 提示高风格暴露）；
  - **6 周期自动寻峰与低相关贪心推荐**：基准组在 `T+1/3/5/10/20/60` 中自动取 $\arg\max |\text{RankICIR}|$ 作为 `best_horizon`；全库赛马在满足 $|\text{RankIC}| \ge 0.015$、$|\text{NW-}t| \ge 1.96$ 与 20bps 费后多空为正的候选中，按 $|\text{RankICIR}|$ 降序贪心挑选最多 3 个满足任意两两横截面 $|\rho_{\text{Spearman}}| < 0.45$ 的低相关优胜组合，并附白话推荐理由。
- **⑤ 源码位置**：[factor_diagnostic.py](../../../backend/app/quant_studio/factor_diagnostic.py) · [SingleFactorDiagnosticPanel.tsx](../../../frontend/src/features/quant/SingleFactorDiagnosticPanel.tsx) · [FactorTournamentPanel.tsx](../../../frontend/src/features/quant/FactorTournamentPanel.tsx)

### 5.7 机构级回测评测严谨性、5 合 1 因果择时与 Multi-Pod 因果月末滚动（`QR1–QR6`）
- **① 扣无风险利率夏普、超额最大回撤与 FIFO 闭环胜率**：
  - 机构夏普 $\text{Sharpe}_{r_f} = \frac{\bar{r}_d - r_f / 252}{\sigma_d} \sqrt{252}$（默认 $r_f = 2.0\%$，保留 `sharpe_raw_rf0` 对照）；
  - 超额最大回撤定义在相对净值 $R_t = \text{NAV}_t / \text{BenchNAV}_t$ 上；FIFO 闭环按个股先进先出队列精确匹配每笔买卖成本与卖出净收入（无闭环交易按 ADR-02 返 `None`）；
  - **双轨受阻率**：将 `insufficient_cash` / `min_lot_size` 等碎股尾款剥离至 `sizing_blocked_count`，体检红黄绿牌仅采用真实流动性受阻率 `market_blocked_rate = market_blocked / (trades + market_blocked)`；
  - **三定位标尺**：`index_enhancement`（重超额/IR/超额回撤，豁免熊市绝对夏普误杀）、`absolute_return`（重夏普/绝对最大回撤）、`multi_asset`（重低波与稳健回撤）。
- **② 5 合 1 严格因果择时外挂与 Multi-Pod 零前视**：
  - `timing_overlays.py` 统一提供 `thermometer` / `causal_hmm` / `vol_rsrs`（成交量加权右偏 RSRS：$z_t \cdot R^2_t \cdot \beta_t$，严格 $\le t$）/ `market_breadth`（站上 MA20 占比）/ `macro_erp`（10Y 因果分位，缺库降级 `1.0x`），全部通过截断微扰零前视检验（`max_diff < 1e-12`）；
  - `multi_pod.py` 默认 `rebalance_mode="causal_monthly"`：每月末严格仅用 $[t-L, t)$ 历史协方差重算权重、扣除换手成本，并对回撤阶梯减仓腾出的闲置资金按日计入 `cash_parking_rate_annual / 252` 避险收益；支持股票/ETF 轮动/期货对冲异构三轨合舱。
- **③ 模拟盘拆单建议与止损预警线（纯提示零自动下单）**：
  - 明日建议调仓单按 `order_adv_ratio = target_notional / ADV_20d` 分档给出 `>3% → VWAP 分4段`、`1%~3% → TWAP 分2-3段`、`<1% → 开盘限价单` 及平方根冲击预估；持仓明细按成本价与持仓期最高价给出止损线/跟踪止盈线与预警状态徽章。
- **⑤ 源码位置**：[backtest_vectorized.py](../../../backend/app/quant_studio/backtest_vectorized.py) · [timing_overlays.py](../../../backend/app/quant_studio/timing_overlays.py) · [multi_pod.py](../../../backend/app/quant_studio/multi_pod.py) · [BacktestRigorPanels.tsx](../../../frontend/src/features/quant/BacktestRigorPanels.tsx)

### 5.8 因子四类角色分层、0-LLM 固化体检档案与 PIT 排雷闸门（`QF1–QF6`）
- **① 四类因子角色确定性分类与固化档案（`factor_dossier.py`）**：
  - 按元数据语义、实测单调性/稳定性与 183 维正交结构将每个因子自动归类为 4 类角色之一：`ranking_alpha`（主攻排座次）、`screening_filter`（尾部排雷闸门）、`risk_style`（风险/风格基准）、`thematic_overlay`（主题/事件催化），人工通过 `POST /factors/{factor_id}/role` 改标后标记 `usage_role_source = "manual"` 永不被自动刷新覆盖；
  - 每次入库或批量刷新时以 `llm_calls = 0` 将压缩体检档案（6 组对照、自动寻峰 `best_horizon`、实测方向 `empirical_direction`、183 维正交摘要与 `pit_watermark`）持久化至 `quant_factor_version_v1.audit_report_json["intake_dossier"]`（同时保留已有 `ai_memo`）；当最新 PIT 面板日期晚于档案水印时自动提示 `dossier_stale = True`。
- **② 通用 PIT 因子底部淘汰排雷闸门（`factor_gates`）**：
  - 在声明式策略流水线的 `hard_filters` 之后、`combine_factors` 打分之前，按每个交易日 $t$ 严格 $\le t$ 截面有效样本，将 `direction * factor_value` 落入最差 `drop_bottom_pct`（`0.05 ~ 0.50`）分位的标的剔除，缺失值支持 `keep` / `drop`（遵循 ADR-02 绝不填 0），并通过截断微扰零前视校验（`max_diff < 1e-12`），闸门因子自动并入策略血缘 `upstream_factors_json`。
- **③ AI 全链路副驾闭环（受控 `confirm_paid_llm=True`）**：
  - AI 因子档案师（1–10 因子打包写入永久缓存 `ai_memo`）、AI 策略架构师（`< 8 KB` 固化档案压缩 + `DeclarativeStrategyConfig.model_validate` 白名单消毒生成排座次 + `factor_gates` 草案）、投委会 Postmortem 输出结构化 `suggested_config_patch` 一键带入 Tab 3 生成新版策略（绝不覆盖旧策略）。
- **⑤ 源码位置**：[factor_dossier.py](../../../backend/app/quant_studio/factor_dossier.py) · [declarative_strategy.py](../../../backend/app/quant_studio/declarative_strategy.py) · [copilot_factor_dossier.py](../../../backend/app/quant_studio/copilot_factor_dossier.py) · [copilot_strategy_architect.py](../../../backend/app/quant_studio/copilot_strategy_architect.py) · [CopilotStrategyArchitectDrawer.tsx](../../../frontend/src/features/quant/CopilotStrategyArchitectDrawer.tsx)

### 5.9 自适应客观评价体系（Adaptive Verdict v2）与 A 股历史剧本档案馆（`AE1–AE5`）
- **① A 股 10 年历史剧本档案馆（`regime_archive.py`）**：
  - 固化 **9 段连续无重叠主周期剧本（`R01–R09`，`2017-01-03 ~ 2026-12-25`）** 与 **3 段极端压力/脉冲窗（`S01` 2020 疫情休克、`S02` 2024 微盘踩踏、`S03` 2024.924 踏空脉冲）**；只读加载 `QDCData/cn_index_1d/full`（或 `qdc_market.sqlite` `index_daily`）计算四大宽基（`000300 / 000905 / 000852 / 399006`）区间收益、最大回撤、大小盘差 `small_minus_large`、沪深 300 波动率与日均成交额（缺数返 `None` 严守 ADR-02）；
  - 用户自定义区间与复盘学习笔记原子持久化至 `quant_lake/regime_archive_user.json`（零 DDL 迁移，内置剧本禁止改起止日或删除 `409`）；`rank_strategies_on_regime` 只读扫描全库已完成回测 `equity.parquet` 排出该剧本下的实战选将榜。
- **② 相对基准动态标尺、双窗切片与精选组合互补雷达（`adaptive_eval.py`）**：
  - 同期基准对照输出 `drawdown_ratio` $= \frac{|\text{strategy\_max\_dd}|}{\max(|\text{benchmark\_max\_dd}|, 0.01)}$、`sharpe_delta`、`calmar_delta` 与 `positive_year_ratio`；对全库剧本逐一给出客观通关等级（`excel / pass / weak / fail`）；
  - 双窗切片同步核算 `modern_era_2019_plus`（注册制时代 `R03–R09`）与 `guojiutiao_era_2024_plus`（新国九条时代 `R07–R09`），并强制附带 `full_period_stress`（全周期最大回撤、2019 前最大回撤、最痛年份与最痛剧本）；
  - 场景画像读取五档市场温度计切片（`regime_label`、`strategy_annual_return`、`excess_annual_return`）提炼优势与弱势环境；精选组合互补雷达只读比对 `validated / production_paper` 精选旗舰与核心腿的相关系数及 **20% 混仓** `marginal_sharpe_delta` / `marginal_dd_delta`，输出 `flagship_self`（查看旗舰组合自身时自动跳过其自有子腿，标示 `👑 当前精选旗舰基准`） / `high_diversifier` / `moderate_complement` / `redundant_overlap` / `dilutive`。
- **③ Adaptive Verdict v2 双轨判定（`quantVerdictEngine.ts`）**：
  - 先查 **4 条不可妥协底线**（`vectorized` 封顶观察、受阻率 `> 25%` 或年化换手 `> 3000%` 红牌、`DSR < 35%` 红牌、OOS `≥ 120` 日且 `oos_sharpe < -0.20 & oos_excess < -5%` 红牌），再按 **`🛡️ 核心压舱石（全周期主考）`** 与 **`🎯 卫星战术（2019+ 现代窗主考 + 全周期回撤 > 30% 强制顶部橙色披露条）`** 双轨动态判定，并确保单指标 KPI 徽章与警告标签同步对齐同期基准相对门槛。
- **④ 多态能力单一事实源与透明降级契约（`QH1–QH4`）**：
  - `strategy_capabilities.py` 确定性输出 5 种策略形态（`declarative_stock` / `multi_pod` / `multi_asset_etf` / `futures_hedge` / `python_event`）及 8 项能力布尔值，驱动统一回测/信号预览/2D 扫参/Walk-Forward/单股归因路由，并对历史缺少 `regime_breakdown` 的旧回测在详情页只读动态补算五档温度计切片（`writes_performed = False`）；
  - 核心计算模块禁止静默吞错：所有可降级异常强制写入 `logger.warning` 并向响应附带 `degraded_warnings: list[str]`，前端 Tab 4 / Tab 6 渲染可见黄色降级提示条，配合 AST 静态门禁防复发。
- **⑤ 源码位置**：[strategy_capabilities.py](../../../backend/app/quant_studio/strategy_capabilities.py) · [regime_archive.py](../../../backend/app/quant_studio/regime_archive.py) · [adaptive_eval.py](../../../backend/app/quant_studio/adaptive_eval.py) · [quantVerdictEngine.ts](../../../frontend/src/features/quant/quantVerdictEngine.ts) · [BacktestAdaptiveEvalCard.tsx](../../../frontend/src/features/quant/BacktestAdaptiveEvalCard.tsx) · [MarketRegimeArchivePanel.tsx](../../../frontend/src/features/quant/MarketRegimeArchivePanel.tsx) · [useLatestAsync.ts](../../../frontend/src/features/quant/useLatestAsync.ts)

---

## 六、06 外部参考与 4 类主体人工备注气泡

> **前端入口**：`/?view=global_ref`（独立第 6 一级主战区）＋ 领域 / 节点与对象 / 个股 / 假设账本 4 处个人研判备注与气泡区

### 6.1 6 大只读外部参考分类与 0-LLM 规则解读（`E5`）
- **① 数据源与原始口径**：DuckDB 零拷贝只读直查 `D:\数据\QDCData`，0 应用库写入、0 默认 LLM 调用（`POST /api/v2/global-ref/ai-brief` 强制 `confirm_paid_llm=true` 否则 403）：
  1. **大宗商品与期现结构（56 品种）**：`cmo_commodity`、`cn_spot_basis`、`cn_futures_inventory`、`cn_futures_receipt`、`cn_opt_commodity_1d`——展示现货/主力价、基差（现货 − 期货）、库存/仓单变化与期限结构（Contango 正向市场 vs Backwardation 现货升水短缺）；
  2. **航运、能源与农业（物理供给）**：`imai_shipping`（BDI/BDTI/SCFI 等运价）、`imai_eia`（美国原油/汽油周度商业库存与产量变动）、`imai_usda`（全球主粮/油料供需库消比，按国家汇总防重复）；
  3. **美股龙头与 13F 机构持仓**：`us_stocks_1d`、`us_fundamentals`、`imai_insthold`——**严格显式标注 13F 存在最长 45 天季度披露滞后**；
  4. **港股与 CCASS 托管持股**：`hk_daily`、`hk_fin_statements`、`cn_hk_ccass`——追踪外资/券商/港股通席位持股集中度与托管比例变动；
  5. **关税、制裁原文与全球贸易干预（GTA）**：`intl_tariff`、`intl_trade_measures`——直出原条目与影响品目，绝不臆造税率弹性；
  6. **全球宏观利率与汇率**：优先读 `market_macro_erp_panel`，缺失项自动降级直读 `QDCData/{cn_rate_cn,cn_fx_1d,global_index_1d}`。
- **② 0-LLM 规则解读与板块字典**：基于确定性趋势/分位/库存阈值规则（`impact_rules.py`）生成客观方向摘要与可能受影响的产业链参考池（并过滤 1–2 字符短英文词防止 `"CU"` 误匹配 `"Securities"` 等噪声），**明确标示“仅供参考，不自动改写任何 A 股标的或领域评分”**。
- **⑤ 源码位置**：[queries.py](../../../backend/app/global_ref/queries.py) · [impact_rules.py](../../../backend/app/global_ref/impact_rules.py) · [GlobalRefPage.tsx](../../../frontend/src/features/globalRef/GlobalRefPage.tsx)

### 6.2 4 类研究主体人工研判备注与外部影响源气泡（`E6` · ADR-22）
- **核心理念**：海外商品/美股/关税与 A 股个股或产业链节点的映射关系随商业模式动态变化，用自动关键词硬挂既脆弱又易误导。因此系统把**“连接权”完全交还给研究员本人**：
  - 在 **领域 / 节点与标准对象 / 个股尽调 / 研究假设账本** 四类主体页面中，用户均可手写结构化个人备注（`user_research_note_v1`），并通过「+ 增加外部影响源」按钮从 `06 外部参考` 中手动勾选关联条目（`user_external_signal_link_v1`）；
  - 已挂载条目以**气泡**呈现并实时拉取最新数值摘要；点击气泡滑出右侧 `ExternalSignalDetailDrawer` 查看完整走势与规则解读，支持一键直达 `06 外部参考` 深度查看并通过顶栏 `←` 秒退回原页面（Keep-Alive 完整保活备注与气泡）；
  - 复制 Obsidian Markdown 卡片时自动将个人研判备注与已挂载外部影响源气泡一并富集输出（纯前端剪贴板，零写盘）。
- **⑤ 源码位置**：[service.py](../../../backend/app/research_notes/service.py) · [ResearchNoteAndSignalsCard.tsx](../../../frontend/src/components/research/ResearchNoteAndSignalsCard.tsx) · [ExternalSignalDetailDrawer.tsx](../../../frontend/src/components/research/ExternalSignalDetailDrawer.tsx)

# 20 · 第十阶段施工 SOP：新闻情报中心 QDC 四桶分流、`rev=4` 边角色融合与未入图实体反哺升级（包 `N0–N3` → `v2.11-news-intel-pro`）

> **文档角色**：第十阶段「新闻与事件分析（M3 · `/?view=news`）」系统性升级施工与验收 SOP（已获用户拍板：5 项能力全量打包 + 按需精读保持 **`qwen` 默认路由（保留手动切 `deepseek`）** + QDC `imai_news` 按日清洗分桶**同时接入 `qdc_eod_update` 盘后一键更新** + 暂不拓展 QDC 公告/研报等其余数据目录）。  
> **建立日期**：2026-12-18（基于 `v2.10-graph-quant-ready` 源码、正式 `serendipity_app.sqlite` `rev=4` 与 `D:\数据\QDCData\imai_news` / `imai_infolayer` 实测基准）  
> **实时进度与逐包验收流水**：施工完成后仅记入 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [closeout-ledger.md](closeout-ledger.md)，本 SOP 不堆叠日期流水。

---

## 一、核心目标与实证校准口径

在**完整保留 M3 核心横/纵向标准对象图谱遍历筛选引擎（`source_low` → `4 通道召回 + entry/horizontal/vertical/company 图谱遍历` + 宏观共享分支 → `article_navigation_v1` 轻导航 → `navigation_research_v1` 按需精读）**的前提下，一次性解决实查暴露的 5 项核心短板：

1. **核心筛选原样保留 + 全面吃上 `rev=4` 边角色（`role_type / polarity / lag`）**：
   - **不修改 `traversal.py` 现有冻结筛选 Prompt 哈希**（零破坏历史 `45,861` 条筛选任务与 `64` 篇冻结轻导航）；
   - 将 `matching_network_snapshot_v2` `rev=4` 已补标完成的 `role_type / polarity / lag` 向后兼容透传进 `navigation.py` 轻导航关系线索（作为背景提示，绝不写死结论）以及 `projections.py` 全站只读投影（工作台/领域/个股/新闻页均直观呈现传导角色与时滞）。
2. **QDC `imai_news` + `news_security_link_scored` 0-LLM 清洗与四桶人工选篇收件箱**：
   - 基于 2026-12-08 单日 `4,166` 条 `imai_news` 与 `359` 篇历史筛选新闻的 0-LLM 离线实测：不做容易漏新闻的“Top-20 硬截断”，也不拿 GPU 每天编码 3,000 条原文，而是采用 **毫秒级前置清洗（去 `is_repost` 转载、去礼仪/外交通稿、去 `<120字` 纯盘中涨跌播报与 `<60字` 无关联 `sina` 碎片）+ 四桶分级全量保留（`direct` 直接点名自选/领域股、`graph` 间接命中图谱标准对象、`macro` 宏观/政策/海外核心催化、`rest` 其余去重可搜原文）**；
   - 既支持在 `/?view=news` 按交易日一键触发导入（`0` LLM），也**同步升级 `platform_data/eod_update.py` 盘后一键更新**复用该清洗分桶逻辑（严格 `llm_calls=0`，绝不自动触发任何付费筛选或轻导航）。
3. **收件箱一站式右侧深读抽屉（`SlideOverDrawer`）**：
   - 在收件箱点击任意新闻直接侧滑展示：原文 + ADR-14 时间精度 + 转载来源折叠 + 0-LLM 预命中胶囊 + 已冻结轻导航正/负/不确定机制分组（带 `rev=4` 边角色色标）+ 宏观共享解释 + **内嵌多轮按需精读问答框**（保留 `qwen` 默认与 `deepseek` 手动切换）+ `<ResearchActionBar />` + Obsidian 纯剪贴板卡片，告别来回切 3 个 Tab。
4. **费用门禁统一、槽位联动与历史失败单篇断点重试**：
   - 为 `POST /api/v2/text-research/ask` 补齐 `confirm_paid_llm=true` 403 门禁与 `slot_health` 脱敏上报；
   - 新增单篇失败任务断点重试接口（针对历史 `10` 条及后续 `failed` 轻导航/筛选任务，自动复用已完成的 `source_low` 和筛选结果，仅补跑失败环节，受 `confirm_paid_llm=true` 与进程互斥锁保护）。
5. **高质量「未入图高频实体线索」面板（`0` LLM，反哺 M2 图谱生长）**：
   - 从 `news_event_profile_v2` 只读聚合高频未入图实体（如实库已测出的 `英伟达 / Lumentum / Anthropic / Meta / 美光科技 / 国际油价`），严格落实 4 道质量机制：① 过滤停用词、通用财报指标、宽基指数并压低纯 `[market]` 连板播报权重；② 按原文 `claim` 语境做**同名异义切簇**；③ 剔除 `standard_object_v2` 已有 `name/aliases` 并归并**相似表达**；④ 绝不直插空壳对象，仅输出带代表性原文与建议类型的线索包，一键带入 M2 领域配置向导或正规对象创建流水线。

---

## 二、不可触碰的工程红线

1. **0 新增数据库表、0 破坏历史冻结记录**：`v2/db/schema_app_core.sql` 维持 **`84`** 张核心表，永不执行 `DROP TABLE`；**严格禁止修改 `traversal.py` 的筛选 Prompt 常量（`CONTRACT`/`PROMPT`/`DEEPSEEK_CONTRACT`/`DEEPSEEK_PROMPT`）** 与 `object_relation_proposal_v1.json`，确保全部历史筛选与冻结轻导航零哈希失效；全站活跃路由净增 **4 条**（`316 -> 320`，`news_policy.py` `15 -> 19`）；封存多 Agent 保持 `0` 导入 `0` 挂载。
2. **只读三库与零费用红线**：本程全程 **`llm_calls=0`**，不对正式三库（`D:\数据\QDCData`、`data/serendipity_v2.db`、`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）做任何写操作；所有单测与真浏览器验收均在 `_tmp/<tag>/` 隔离副本执行并在提交前删净。
3. **时间守卫与费用安全**：严守 ADR-01（三时间分离）、ADR-05（冻结文本永不加减量化分）、ADR-10（Obsidian 纯剪贴板 0 写盘）、ADR-14（盘中硬拦截、`mode="eod_research"` 显式标注）；`POST /api/v2/text-research/ask`、`POST /api/v2/news-policy/manual-navigate`、`POST /api/v2/news-policy/retry-failed` 均强制校验 `confirm_paid_llm=true`（未确认返 `HTTP 403`，`llm_calls=0`）；保持自动定时调度关闭；严禁读取或打印 `.env`。
4. **代码与前端红线**：严禁 `datetime.utcnow()`；新增及修改前端文件 `0 ': any'`、`0 <canvas>`、主包 `index-*.js < 500 KB`、双主题与 `prefers-reduced-motion` 完整适配；不碰研究 `.venv`、`tmp_pdf2.txt`、`D:\个人知识库` 及既有 11 个黄金标签；不引入新 pip 或 npm 重型依赖；本程不拓展 `imai_events`、`imai_research`、`cn_revenue_segment` 等非新闻目录。

---

## 三、分包施工蓝图（4 个原子包：`N0–N3`）

### 包 `N0` · `rev=4` 边角色融合、按需精读门禁/槽位联动与失败单篇断点重试
- **目标**：在不破坏任何历史冻结哈希的前提下，打通 `rev=4` 边角色到轻导航与全站只读投影，并补齐按需精读门禁与单篇失败重试后端。
- **关键改动**：
  1. **`rev=4` 边角色透传（`v2/backend/app/news_policy/navigation.py` + `projections.py`）**：
     - `navigation.py`：构建发给 `article_navigation_v1` 的 `relations[ref]` 时，若对应边存在 `role_type / polarity / lag`，向后兼容附带这 3 个可选字段（历史无标注旧边不注入多余 `None` 键，确保旧冻结 `packet_hash` 校验 100% 兼容）；
     - `projections.py`：`target_impacts`、`shared_impacts`、`brief_impacts` 只读投影在返回对象影响与传导链路时，附带最新已发布快照上对应边的 `role_type / polarity / lag`（严格保持 `llm_calls=0, writes_performed=False, formal_score_impact=False`）。
  2. **按需精读门禁与槽位联动（`v2/backend/app/api/text_research.py` + `v2/backend/app/news_policy/research.py`）**：
     - 保持 `research_routes.py` 的 **`qwen` 默认路由**（保留 `qwen` / `deepseek` 手动切换）；
     - `api/text_research.py`：`Question` 增加 `confirm_paid_llm: bool = False`，未显式传 `true` 时直接返回 `HTTP 403`（`llm_calls=0`）；同步核对既有单测如有调用 `/ask` 补齐 `confirm_paid_llm=True`；
     - `research.py`：在传输调用成功或异常（402/401/403/429）时实时回写 `app.llm.slot_health.record_runtime_slot_status`（仅脱敏状态）。
  3. **单篇失败任务断点重试（`v2/backend/app/news_policy/inbox_service.py` + `v2/backend/app/api/news_policy.py`）**：
     - 新增 `POST /api/v2/news-policy/retry-failed`（`news_policy.py` `15 -> 16`）：入参 `news_id`、`confirm_paid_llm: bool = False`、`mode: str = "eod_research"`；未确认返 `HTTP 403`；进程互斥；仅对存在失败记录（`news_navigation_job_v2.status='failed'` 或未完成筛选 run）的新闻执行断点续跑，复用已完成 `source_low` 与已成功筛选任务（已全部成功时返回 `reused=True, llm_calls=0`）。
- **验收标准**：`pytest -m core` 全绿；`traversal.py` 筛选 Prompt 常量 0 改动；全站活跃路由 `316 -> 317`；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `N1` · QDC 0-LLM 清洗与四桶收件箱引擎、详情聚合、`eod_update` 联动与「未入图高频实体线索」（`+3` 路由 `317 -> 320`）
- **目标**：交付毫秒级 QDC `imai_news` + `news_security_link_scored` 0-LLM 清洗分桶引擎、盘后一键更新集成、抽屉全量详情聚合与 4 道质量机制的未入图实体线索接口。
- **关键改动**：
  1. **QDC 新闻清洗与四桶分流引擎（新增 `v2/backend/app/news_policy/qdc_triage.py`，`0` LLM）**：
     - **前置硬清洗**：过滤 `is_repost=True`（记录同 `origin_news_id` 转载计数供前端折叠展示）、礼仪/外交/政治通稿正则过滤、`<120` 字纯盘中涨跌播报与 `<60` 字无关联 `sina` 碎片过滤；
     - **毫秒级四桶分流**（全量保留绝不丢原文）：
       - `direct`（桶 1）：只读 `D:\数据\QDCData\imai_infolayer\news_security_link_scored`（文件缺失时安全降级为标题/正文代码匹配，绝不报错），命中个人自选池 `user_watchlist_item_v1` 或已建领域成分股（`rel_tier in {'high', 'mid'}`）；
       - `graph`（桶 2）：本地标准对象词典/别名 + 轻量 TF-IDF 命中最新已发布 `matching_network_snapshot_v2` 标准对象，产出 Top 3 预计命中对象胶囊与关联领域；
       - `macro`（桶 3）：宏观/政策/央行/大宗商品/海外科技巨头催化白名单；
       - `rest`（桶 4）：其余已清洗有效财经原文（完整保留可搜索）。
     - **接入盘后一键更新（`v2/backend/app/platform_data/eod_update.py`）**：升级 `news_import` 步骤复用上述清洗与四桶优先级选择（`news_limit` 默认提至 `300`，上限 `1000`，优先导入全部 `direct` + `graph` + 高优先 `macro` + 其余清洗原文，严格维持 `llm_calls=0`，绝不自动触发筛选/轻导航）。
  2. **高质量「未入图高频实体线索」引擎（新增 `v2/backend/app/news_policy/entity_clues.py`，`0` LLM）**：
     - 只读扫描 `news_event_profile_v2`（`status='succeeded'`），落实 4 道质量机制：
       - ① **泛词与噪音过滤**：剔除通用停用词、通用财报指标、宽基指数与纯匿名代词，并对非纯涨跌事件（`technology / order / capacity / policy / corporate / price / financial`）赋予高权重、压低纯 `[market]` 连板复述权重；
       - ② **同名异义语境切簇**：对同字面词结合各自 `category` 与 `claim` 文本特征（字符 n-gram / 关键词上下文相似度）区分不同语义簇（如科技公司 vs 大宗商品），每簇附带最多 3 条代表性新闻原文 `claim` 与 `news_id`；
       - ③ **已入图剔除与相似表达归并**：剔除与 `standard_object_v2`（`name` + `aliases`）重合的实体，并将剩余高度相似表达归并为“主候选名 + 候选别名列表”；
       - ④ **正规创建对接载荷**：绝不直接写 `standard_object_v2`，为每条线索输出 `suggested_kind`、`distinct_news_count`、`non_market_event_count`、`sample_claims` 与可直接带入 M2 Tab 3 领域配置向导 / 正规 `object_graph/creation.py` 的结构化 `wizard_seed` 载荷。
  3. **收件箱增强与新增 3 条路由（`v2/backend/app/news_policy/inbox_service.py` + `v2/backend/app/api/news_policy.py`，`16 -> 19`，全站 `317 -> 320`）**：
     - 升级 `GET /api/v2/news-policy/inbox`：新增 `bucket` 筛选（`all | direct | graph | macro | rest`）、`status` 支持 `failed`、返回 `bucket_counts`（四桶计数）、每条新闻附带 `bucket`、`repost_count`、`direct_linked_stocks`、`predicted_objects`（Top 3 0-LLM 预命中胶囊）与 `failure_summary`；
     - 新增 `POST /api/v2/news-policy/qdc-import`（`0` LLM，可选 `target_date`、`sources`、`limit=300`、`apply_noise_filter=True`，按日从 QDC 只读清洗导入至应用库并返回导入/过滤统计）；
     - 新增 `GET /api/v2/news-policy/inbox/{news_id}/detail`（`0` LLM 只读聚合右侧深读抽屉所需的全部数据：原文全文、ADR-14 时间信息、转载信息、0-LLM 预命中、已冻结轻导航分组含 `rev=4` 边角色、宏观共享解释、失败诊断及已有按需精读问答记录）；
     - 新增 `GET /api/v2/news-policy/unmapped-entity-clues`（`0` LLM 只读，支持 `min_news_count=2`、`exclude_market_only=True`、`limit=30`）。
  4. **核心单测（`v2/backend/tests/core/test_news_intelligence_upgrade.py`）**：全面覆盖 `rev=4` 边角色透传与旧冻结兼容、`/text-research/ask` 403 门禁与默认 `qwen` 路由、`/retry-failed` 403 与复用逻辑、QDC 清洗与四桶分流（含 `news_security_link_scored` 缺文件降级）、`eod_update` 联调 `llm_calls=0`、以及 `entity_clues` 4 道过滤/切簇/归并逻辑。
- **验收标准**：`pytest -m core` 全绿；全站活跃路由精确 **`320`** 条（`news_policy.py = 19`）；封存多 Agent `0` 加载；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `N2` · 前端升级：四桶收件箱、QDC 按日导入、一站式右侧深读追问抽屉与未入图实体线索面板
- **目标**：让 `/?view=news` 成为“1 分钟扫四桶选篇 → 抽屉内看轻导航 + 追问精读 → 高频新实体一键反哺 M2”的一站式情报工作台。
- **关键改动**：
  1. **强类型 API（`v2/frontend/src/api/news.ts` + `api/client.ts`）**：补齐 `qdc-import`、四桶 `inbox`、`inbox/{news_id}/detail`、`retry-failed`、`unmapped-entity-clues` 及 `/text-research/ask` `confirm_paid_llm` 参数的严格 TypeScript 类型（`0 ': any'`）。
  2. **升级收件箱（`v2/frontend/src/components/news/NewsInboxPanel.tsx`）**：
     - 顶部新增 **「QDC 按日导入（0 LLM）」**工具条（日期选择 + 一键导入按钮 + 导入清洗回执胶囊）；
     - 新增 **四桶快捷切换胶囊**（`全部 / 直接点名自选与领域 / 间接命中图谱 / 宏观政策海外 / 其余原文`，各带精确计数）与 `失败待重试` 过滤；
     - 列表每行展示：ADR-14 时间精度徽标、转载折叠徽标（`+N 转载`）、直接点名 A 股胶囊、0-LLM 预计命中标准对象胶囊；对 `failed` 状态提供单篇重试快捷入口。
  3. **新增一站式右侧深读抽屉（`v2/frontend/src/components/news/NewsDetailDrawer.tsx`，复用 `SlideOverDrawer`）**：
     - 点击收件箱任意新闻侧滑打开，从上到下集成：① 完整原文与来源/时间守卫提示；② 0-LLM 直接/间接预命中胶囊；③ 已冻结轻导航分组卡片（`positive / negative / neutral / uncertain` + **`rev=4` 边角色与时滞色标徽章**）与宏观共享解释；④ 失败任务诊断卡 + **单篇断点重试**（带 `confirm_paid_llm` 勾选）；⑤ **内嵌多轮按需精读问答区**（选定命中对象直接追问，支持 `qwen` 默认 / `deepseek` 切换，强制 `confirm_paid_llm` 确认勾选与脱敏 `slot_health` 徽标）；⑥ 底部 `<ResearchActionBar />` 与 Obsidian 纯剪贴板卡片。
  4. **新增「未入图高频实体线索」面板（`v2/frontend/src/components/news/UnmappedEntityCluesPanel.tsx`，独立 `lazy()` 拆包，挂入 `NewsIntelligencePage.tsx`）**：
     - 展示过滤泛词与纯涨跌播报后的高价值未入图实体卡片（含语义簇标签、出现篇数、非涨跌事件数、相似别名胶囊、代表性原文 `claim` 折叠预览）；
     - 每张线索卡提供 **「带入 M2 领域配置向导」** 按钮（跳转 `/?view=domain&section=config` 并预填向导上下文，绝不绕过正规对象创建流水线）。
  5. **全站投影角色徽章联动**：在新闻「对象影响与传导」与工作台/领域新闻影响卡片上同步展示 `rev=4` 边角色与时滞小徽标。
- **验收标准**：`npm run build` 零错、主包 `index-*.js < 500 KB`、`UnmappedEntityCluesPanel` 独立懒加载、全部新闻相关前端文件 `0 ': any'`、`0 <canvas>`。

---

### 包 `N3` · 全量回归、隔离双主题真浏览器总验收、32 份手册同步与打标 `v2.11-news-intel-pro`
- **验收步骤**：
  1. **后端核心回归**：在 `v2/backend` 独跑 `C:\veighna_studio\python.exe -m pytest -m core -q --basetemp ../../_tmp/pytest-n3`（跑完即删 `_tmp/pytest-n3`），核验全绿、`320` 活跃路由（`news_policy.py = 19`）、`84` 核心表、`0` `datetime.utcnow()`、`traversal.py` 筛选 Prompt 0 改动、封存多 Agent `0` 加载。
  2. **前端构建与静态审计**：`v2/frontend` 执行 `npm run build` 零错、主包 `index-*.js < 500 KB`、`0 ': any'`、`0 <canvas>`、`client.ts`/`styles.css` 薄出口。
  3. **隔离双库 × 双主题真浏览器总验收**：复制双库至 `_tmp/news-n3/` 起隔离端口（后端 `18764`、前端 `15214`，`SERENDIPITY_SKIP_DOTENV=1`，`llm_calls=0`），在 **`dark` 与 `light` 双主题**下逐项验收：
     - ① `/?view=news` 四桶胶囊与计数正常切换，筛选 `failed` 能看到历史失败任务；
     - ② 在隔离库上点击「QDC 按日导入（0 LLM）」（可选 1 天真实 `2026-12-08`，如隔离环境可只读访问 `D:\数据\QDCData`）成功导入清洗后新闻并刷新四桶计数（`llm_calls=0`）；
     - ③ 点击一条已导航新闻滑出 `NewsDetailDrawer`：正常展示原文、冻结轻导航正/负分组与 `rev=4` 边角色徽章、内嵌按需精读区默认显示 `qwen`（可切换 `deepseek`）且未勾选 `confirm_paid_llm` 时提交被严格拦截（`403` / 禁用，`llm_calls=0`）；
     - ④ 点击一条 `failed` 新闻验证单篇重试未勾选确认时被严格拦截（`403` / 禁用，`llm_calls=0`）；
     - ⑤ 切入「未入图高频实体线索」面板正常渲染实库高质量线索（如 `英伟达 / Anthropic / Lumentum / Meta` 等，无“公司/净利润”泛词污染），点击「带入 M2 领域向导」顺畅跳转并预填；
     - ⑥ 全程 `0` 控制台错、`0` 意外 HTTP >= 400、`0 <canvas>`、`0` 写盘 `D:/个人知识库`；验完关停并删净 `_tmp/news-n3/`。
  4. **正式三库只读核验、32 份手册同步与打标**：
     - 只读核验正式三库 0 变更（`serendipity_app.sqlite` `165` 表 `rev=4` 完好、`quick_check=ok`、`qdc_market.sqlite` `21` 表 `quick_check=ok`、`data/serendipity_v2.db` `rev=3` 完好）；
     - 按 `serendipity-handbook-sync` 同步 `00/02/03/04/05/06/modules/03-news-and-events.md/milestones/closeout-ledger.md` 与 `AGENTS.md`（追加 `v2.11-news-intel-pro` 至黄金标签清单），校验全套 **32 份**手册相对内链 `broken=0, abs_file=0`；
     - 按包原子提交至 `main` 并打附注里程碑标签 **`v2.11-news-intel-pro`**。

---

## 四、建议 `/goal` 两阶段切分

| 阶段 | 包含分包 | 核心交付物 | 预计验收闭环 |
| :--- | :--- | :--- | :--- |
| **第一程** | **`N0` + `N1`** | `rev=4` 边角色透传轻导航与只读投影 + 按需精读 `confirm_paid_llm=true` 门禁 & `slot_health`（保持 `qwen` 默认）+ 单篇失败断点重试 + QDC `imai_news` & `news_security_link_scored` 0-LLM 清洗与四桶引擎（接入 `eod_update`）+ 抽屉详情聚合 + 高质量未入图高频实体线索 4 条后端路由 + 核心单测 | `pytest -m core` 全绿 + `320` 路由核验 + `traversal.py` 0 改动 + `0` `utcnow()` + `llm_calls=0` |
| **第二程** | **`N2` + `N3`** | 四桶收件箱 + QDC 按日一键导入条 + 一站式 `NewsDetailDrawer`（原文/轻导航 `rev=4` 色标/内嵌多轮按需精读/失败重试/动作总线与 Obsidian 卡片）+ 懒加载 `UnmappedEntityCluesPanel`（一键带入 M2 向导）+ 隔离双主题真浏览器总验收 + 32 份手册同步并打标 **`v2.11-news-intel-pro`** | 全量回归 + `npm run build < 500 KB` + 双主题真浏览器验收 + 三库 0 写入核验 + 32 份手册 `broken=0` + 打标 |

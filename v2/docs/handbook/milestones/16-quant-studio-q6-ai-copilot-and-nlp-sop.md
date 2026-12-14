# 16 · 量化工作坊 Q6 拓展施工 SOP：AI 量化副驾、本地 GPU 金融 NLP 与前沿数值 AI（包 Q6A–Q6F）

> **状态**：待启施工 SOP（第六阶段量化拓展，承接 [backlog/quant-studio.md](../backlog/quant-studio.md) 全部 6 项拓展方向；前置基线 [15 · Q4–Q5 SOP](15-quant-studio-q4-q5-ai-ml-and-multi-asset-sop.md) 收口标签 `v2.6-quant-frontier`）  
> **负责范围**：在不耦合「单 Agent 研究实验室」、不增加顶级 Tab 冗余、**零新增 pip 编译依赖**（复用宿主已实证的 `torch 2.13.0+cu130`、`sentence-transformers 6.1.0`、`transformers 5.9.0`、本地 `D:\Serendipity_models\Qwen3-Embedding-0.6B` 与既有 DeepSeek/Qwen LLM 通道）的前提下，全栈落地 **4 项受控生成式 LLM 量化副驾**（Paper-to-Factor 自动编译器、回测/归因/模拟盘一键投委会诊断医生、假设驱动 LLM 因子演进闭环、冻结情报 → Black-Litterman 主观观点草案器）、**1 套本地 RTX 5060 零 Token 费用金融文本 NLP 另类因子工厂**，以及 **3 项前沿因果数值 AI 升级**（因果前向滤波 HMM 市场状态择时、PyTorch 端到端费后可微组合学习 DFL、Multi-Pod 轻量 Contextual Bandit 风险预算微调）（包 `Q6A–Q6F`，计划收口打标 **`v2.7-quant-ai`**）。  
> **本文权威定义**：分包施工动作、LLM 费用与确定性安检门边界、本地 GPU 显存与因果防泄漏纪律、人工授权关口（QG8–QG9）、硬性通过判据与回滚规范；**本 SOP 绝不记录动态执行流水**，逐包实测回执统一写入 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [closeout-ledger.md](closeout-ledger.md)。  
> **并存关系**：本 SOP 与 [AGENTS.md](../../../../AGENTS.md)、[04 决议录](../04-decisions-and-glossary.md)（ADR-01~ADR-20）及 [06 运行与红线](../06-operations-and-guardrails.md) 并行有效。

---

## 一、总体目标、6 方向分包映射与绝对红线

### 1.1 分包总览（6 包 · 推荐拆 2 个 `/goal` 阶段推进）

| 推荐阶段 | 包号 | 对应拓展方向 | 核心主题与交付终态摘要 | 依赖前置 |
| :--- | :--- | :--- | :--- | :--- |
| **阶段 1**（LLM 量化副驾四件套） | **Q6A** | 公共网关 + **方向 1（Paper-to-Factor 编译器）** | `schema_app_core.sql` 幂等追加 `quant_copilot_run_v1`、`quant_alpha_evolve_session_v1`；落地统一受控 `copilot_gateway.py`（强制 `confirm_paid_llm=true`、402 自动切槽 + 实时回写 `slot_health.record_runtime_slot_status`、全量脱敏审计、测试 100% mock `llm_calls=0`）；落地 **Paper-to-Factor 编译器**（注入 60+ DSL 算子表 + 414 列 QDC 字段字典 → 生成 DSL/Python 草稿 + 论文溯源卡 → **强制串过 Q1B AST 安全检查 + 未来函数截断安检门 + 单因子试算**，语法报错受控自修复 `<= 2` 轮） | `v2.6-quant-frontier` |
| **阶段 1** | **Q6B** | **方向 2（投委会 AI 诊断医生）** + **方向 4（冻结情报 → BL Views 草案）** | 落地 **投委会诊断医生**（仅抽取精炼结构化 KPI/Barra/Brinson/受阻委托/IS JSON，不传海量原表 → 输出投委会诊断备忘录 + 参数收紧建议 + 一键并入 Obsidian 卡片）；落地 **冻结情报 → Black-Litterman 观点草案器**（读取左翼冻结 `article_navigation_v1` 与领域景气度 → 产出带原文引用的 `(P, Q, Ω)` 草案，**强制人工审阅勾选后**方可入 Q3A 优化器） | Q6A |
| **阶段 1** | **Q6C** | **方向 3（假设驱动 LLM 因子演进闭环 · 轻量 Alpha-GPT/RD-Agent）** | 落地 `alpha_evolve.py`：实现「经济学假设 → LLM 构造可读 DSL 因子 → 确定性引擎跑未来函数安检 + 单因子检验 + 库内相关性去重 → 反馈 IC/换手/市场状态切片给 LLM → 提出下一轮改进假设」；**严格单步人工点击「推进 1 轮」**（硬上限 `<= 5` 轮、`confirm_paid_llm=true`），每轮强制计入不可删 `quant_trial_ledger_v1`，候选仅入 `candidate` 队列待人工转正 | Q6A |
| **阶段 2**（本地 GPU NLP + 前沿数值 AI + 前端收口） | **Q6D** | **方向 5（本地 RTX 5060 零费用金融文本 NLP 因子工厂）** | 离线零 Token 费用，在独立 GPU 子进程（显存上限 `<= 6 GB`）直接复用本地 `D:\Serendipity_models\Qwen3-Embedding-0.6B` + `torch 2.13.0+cu130` + `sentence-transformers 6.1.0`，按日流式处理 `imai_research_sina`（6.9 万研报）、`cn_analyst_rating/report_rc`（12 万标题）与 `imai_news`（98 万新闻），严格按 `available_date` 防穿越落盘 3 类标准另类因子至 `quant_lake/factors/`：**研报情绪变化（Sentiment Delta）**、**券商观点语义分歧度**、**新闻信息新颖度（30 日质心余弦距离）** | `v2.6-quant-frontier` |
| **阶段 2** | **Q6E** | **方向 6（前沿数值 AI 升级：因果 HMM + 费后可微组合学习 DFL + Multi-Pod Bandit）** | 零新增第三方编译包：① `regime_hmm.py`：纯 NumPy/SciPy 因果前向滤波 Gaussian HMM（**严禁使用全区间 Viterbi / Smoother**，仅用 `P(S_t \| x_{1:t})` 前向概率防泄漏）实现隐状态识别与 **Regime-Aware Factor Timing**；② `dfl_portfolio.py`：PyTorch 端到端费后可微组合学习（直接优化 `Sharpe Loss − 换手成本 − 集中度惩罚`，复用 Q4A `PurgedEmbargoSplitter`）；③ `multipod_bandit.py`：Multi-Pod 因果 EXP3/LinUCB 动态风险预算微调（仅限多策略间预算，不直接选股）；全量强挂 ADR-19 短样本门禁 | `v2.6-quant-frontier` |
| **阶段 2** | **Q6F** | **前端 Q6 集成与总验收打标 `v2.7-quant-ai`** | 维持 6 个顶级 Tab 零冗余，在 Tab 1/3/4/5/6 精准嵌入 AI 副驾抽屉/诊断卡/NLP 因子触发/前沿数值 AI 开关（所有付费操作带显式确认弹窗与脱敏 `slot_health` 徽章、全 SVG 图表 `0 <canvas>`、主包 `< 500 KB`）；全量回归 + 隔离双主题总验收 + 手册同步 + 打标 **`v2.7-quant-ai`** | Q6B + Q6C + Q6D + Q6E |

### 1.2 Q6 专属绝对红线（[ADR-20](../04-decisions-and-glossary.md)）
1. **三大明确禁止事项（不可触碰）**：
   - **绝不让 LLM 直接预测个股未来涨跌或输出“明天买哪几只股票”**（存在严重预训练语料时间穿越 Look-Ahead Bias）；
   - **绝不做无人值守全自动 AI 挖因子并自动上架盘后模拟盘**（所有 AI 生成因子必须强制过 Q1B 未来函数安检门、记入 `quant_trial_ledger_v1` 并由人工审核转正）；
   - **绝不将量化 AI 副驾强耦合入「单 Agent 研究实验室」**（[ADR-16](../04-decisions-and-glossary.md)，继续独立运行在宿主 V2 后端，零触碰 `.venv` 与封存多 Agent）。
2. **付费 LLM 零偷跑与密钥安全铁律**：
   - 所有触发外部大模型的 `/api/v2/quant/copilot/*` 写端点必须校验请求体 **`confirm_paid_llm=true`**，未确认一律返回 `403`；前端严禁自动触发、严禁页面加载或切换 Tab 时触发任何 LLM 请求；
   - 全部自动化单测、离线回归与隔离浏览器验收必须注入 mock transport，严格保持 **`llm_calls=0`**；
   - 复用既有密钥通道与 `app.llm.slot_health.record_runtime_slot_status`（402/401/403/429/healthy 实时回写），严禁读取、打印、记录或返回任何 `.env` 密钥明文或前缀。
3. **因果无泄漏与 GPU 资源安全铁律**：
   - **HMM 因果铁律**：回测与因子择时中**严禁使用全区间 `Viterbi` 或 `Forward-Backward Smoother`**，必须仅用截断至当日的前向滤波概率 `P(S_t | x_{1:t})`（并在 `t` 日参数仅以 `<= t` 扩展/滚动窗口拟合）；
   - **NLP 文本防穿越铁律**：所有研报与新闻文本特征严格以 `available_date`（遵循 [ADR-14](../04-decisions-and-glossary.md)）对齐，盘后发布文本最早仅在 `T+1` 交易决策可见；
   - **本地 RTX 5060 显存限流**：NLP Embedding 批处理与 DFL 深度学习训练均在独立子进程执行，限制显存 `<= 6.0 GB`，结束后释放显存归零；
   - **ADR-19 短样本门禁**：在当前 225 日短样本下，方向 6 的 HMM 择时、DFL 与 Bandit 产出强制标 `short_sample_prototype` 与 `not_for_live_paper=True`，禁止一键部署盘后模拟盘，待用户补齐多年历史年卷后自动解锁。
4. **主客观单向边界与 Obsidian 铁律**：
   - Black-Litterman 观点草案必须人工审阅确认后方可入优化器，且严守 [ADR-05](../04-decisions-and-glossary.md) 绝不反向加减主观总分；
   - 投委会诊断备忘录导出 Obsidian 仍严格走纯前端剪贴板 Markdown 复制（[ADR-10](../04-decisions-and-glossary.md)，零写盘 `D:/个人知识库`）。

---

## 二、人工授权关口（QG8 – QG9）

| 关口 | 涉及包 | 需用户明确确认事项 | 默认安全行为（未获批时） |
| :--- | :--- | :--- | :--- |
| **QG8 · 量化副驾单次真模型冒烟（可选）** | Q6A/Q6B | 是否在隔离副本库上用健康槽位（如 DeepSeek 槽位 1）发起 1 次真实 Paper-to-Factor 与 1 次投委会诊断冒烟（预计费用 `< ¥0.2`） | 全程使用确定性 mock LLM transport 跑通完整前后端、安检门、自修复与审计闭环（`llm_calls=0`） |
| **QG9 · 正式库幂等补齐 2 张副驾表与打标 `v2.7-quant-ai`** | Q6F | 隔离双库双主题总验收全部通过后，对正式 `serendipity_app.sqlite` 幂等创建 `quant_copilot_run_v1` 与 `quant_alpha_evolve_session_v1`（0 测试行），做三库只读核验并在 `main` 创建附注标签 `v2.7-quant-ai` | 所有开发与测试均在 `_tmp/quant-q6*/` 副本执行，零触碰 D 盘正式库 |

---

## 三、分包施工细则（包 Q6A – 包 Q6F）

> **执行纪律**：严格按 `Q6A → Q6B → Q6C → Q6D → Q6E → Q6F` 推进；每包完成「宿主 Python `pytest -m core --basetemp ../../_tmp/pytest-<pkg>` 独跑全绿 + 新增 `tests/core/test_quant_*_q6*.py` 全绿 + AST 0 `datetime.utcnow()` + 清理 `_tmp/` + 单笔原子 Git 提交」后进入下一包。**本 SOP 全程无需安装任何新的第三方 pip 包**（依赖基线已于 `2026-12-15` 实证核实）。

---

### 包 Q6A · 受控量化副驾网关 + 方向 1：Paper-to-Factor 自动编译器

**目标**：建立统一安全、可审计、可 mock 的量化 LLM 副驾网关，并打通“论文/研报/公式文本 → 合法因子草稿 → 确定性安检门 → 失败自修复”闭环。

**目标新增与修改文件**：
- 后端修改：
  - `v2/db/schema_app_core.sql`（幂等追加 2 张轻量元数据表：`quant_copilot_run_v1`、`quant_alpha_evolve_session_v1`；核心表 `81 -> 83` / 兼容全表 `155 -> 157`，同步更新 `v2/backend/tests/core/test_schema_split_d3.py`）
  - `v2/backend/app/api/quant_studio.py`（新增副驾端点：`GET /copilot/status`、`POST /copilot/paper-to-factor`、`GET /copilot/runs`）
- 后端新增：
  - `v2/backend/app/quant_studio/copilot_gateway.py`（统一受控副驾客户端：强制 `confirm_paid_llm=True` 否则抛 403；复用 `app.news_policy.model_transport` / DeepSeek & Qwen 通道，支持 402 自动切健康槽位并实时调用 `app.llm.slot_health.record_runtime_slot_status`；支持可注入 `mock_transport` 供单测与隔离浏览器验收确保 `llm_calls=0`；全量脱敏记录进 `quant_copilot_run_v1`）
  - `v2/backend/app/quant_studio/paper_to_factor.py`（将 `dsl_engine` 真实 60+ 算子清单 + `factor_catalog_qdc` 414 列字段清单与用户输入论文摘要/公式/研报要点拼装为严格 JSON Schema 提示词 → 解析生成 `compute_mode (dsl | python_panel)`、`code_or_expr`、`name`、`category`、`hypothesis` 与论文溯源卡 `provenance` → **自动送入 Q1B `dsl_engine` / `python_runner` AST 检查 + `factor_auditor` 截断微扰未来函数安检门** → 若语法/字段报错，把确定性报错回喂 LLM 受控自修复最多 `2` 轮；最终仅返回可审核草稿与完整安检报告，绝不绕过人工直接 `validated`）
  - `v2/backend/tests/core/test_quant_copilot_paper_q6a.py`

**验收判据**：
- 单测验证（全程 mock `llm_calls=0`）：未传 `confirm_paid_llm=true` 严格返回 403；第 1 轮故意输出非法字段名时自动触发第 2 轮修复并最终通过 DSL 解析与未来函数安检；若 LLM 偷塞 `shift(-1)` 未来函数代码，被 `factor_auditor` 100% 红牌拦截且标记 `lookahead_passed=False`；402 错误触发自动切槽并回写 `slot_health`；`quant_copilot_run_v1` 完整落库且零密钥泄露。

---

### 包 Q6B · 方向 2：投委会 AI 诊断医生 + 方向 4：冻结情报 → Black-Litterman 观点草案器

**目标**：把 Tab 4/5/6 的专业归因量化结果转化为可执行的投委会备忘录，并把 Serendipity 左翼冻结情报桥接成可人工审阅的 Black-Litterman 主观观点草案。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/copilot_postmortem.py`（**投委会诊断医生**：按 `run_id` 或 `paper_portfolio_id` 从既有回测/Brinson/Lite-Barra/DSR/PBO/容量/受阻委托/Implementation Shortfall 抽取精炼结构化摘要 JSON `< 4 KB`（绝不传原始逐笔大表），经 `copilot_gateway` 输出结构化诊断：核心结论、风格赌博/集中度/换手/流动性风险点列表、可执行参数调优建议列表[如收紧 `style_size` 暴露上限、加宽 Rank Buffer]、以及可直接拼入 Obsidian 卡片的 Markdown 诊断段）
  - `v2/backend/app/quant_studio/copilot_bl_views.py`（**冻结情报 → BL 观点草案器**：只读查询 `serendipity_app.sqlite` 近 `lookback_days` 日已冻结的 `article_navigation_v1` 对象/行业影响与领域景气度，经 `copilot_gateway` 汇总成带原文 `news_id`/`title` 引用的结构化 `(target_kind, target_code, view_type, expected_rel_return, confidence_0_1, rationale, evidence_refs)` 草案列表；**强制标 `requires_human_approval=True`**，用户手动勾选/改值后才交由 Q3A `black_litterman.py` 求解，严守 ADR-05 零改主观总分）
  - `v2/backend/tests/core/test_quant_copilot_diag_bl_q6b.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`（新增 `POST /copilot/postmortem`、`POST /copilot/bl-views-draft`）

**验收判据**：
- 单测验证（`llm_calls=0`）：投委会诊断输入负载 `< 8 KB` 且正确覆盖小盘暴露过高/受阻委托集中/DSR 过低场景并产出结构化 JSON + Markdown；BL 观点草案附带真实冻结新闻原文证据引用且未勾选确认前绝不自动修改策略权重，主观 `stock_score_snapshot_v2` 零变化。

---

### 包 Q6C · 方向 3：假设驱动的 LLM 因子演进闭环（轻量版 Alpha-GPT / RD-Agent）

**目标**：用“经济学假设驱动的受控迭代”弥补 Q4 盲目 GP 符号搜索的可解释性短板，同时用不可删 Trial Counter 与人工单步确认彻底锁死过拟合风险。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/alpha_evolve.py`（实现 `create_evolve_session` 与单步 `step_evolve_round`：
    1. 读取初始研究方向/假设与目标股票池；
    2. 调用 `copilot_gateway`（强制 `confirm_paid_llm=true`）基于上一轮检验反馈生成本轮经济学假设 + 1–3 个可读 DSL 候选表达式；
    3. 确定性引擎逐一执行：**Q1B 未来函数截断安检门 → Q1C 单因子检验（RankIC/ICIR/NW t/换手/市场温度计切片）→ 与库内已有 `validated` 因子相关性去重**；
    4. **强制向不可删 `quant_trial_ledger_v1` 追加本轮全部试算次数**，同步更新 DSR 警示；
    5. 校验硬上限 `round_no <= max_rounds`（硬顶 `5` 轮，超限拒绝继续）；通过安检的表达式仅落入 `candidate` 候选池供用户人工点选「采纳注册」或「淘汰」，严禁自动转正或自动建策略）
  - `v2/backend/tests/core/test_quant_alpha_evolve_q6c.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`（新增 `POST /copilot/evolve/sessions`、`GET /copilot/evolve/sessions`、`POST /copilot/evolve/sessions/{id}/step`、`POST /copilot/evolve/sessions/{id}/adopt`）

**验收判据**：
- 单测验证（`llm_calls=0`）：单步推进正确执行“生成 → 安检 → 单因子检验 → 相关性去重 → 反馈下轮”；每次推进精确递增 `quant_trial_ledger_v1`；超过 `max_rounds` 硬上限返回 400；含未来函数候选被拦截且禁止 `adopt`；人工采纳前库内 `validated` 因子数为 0 变动。

---

### 包 Q6D · 方向 5：本地 RTX 5060 零 Token 费用金融文本 NLP 另类因子工厂

**目标**：充分盘活本地 `D:\数据\QDCData` 百万级研报/新闻文本与本地已部署的 `D:\Serendipity_models\Qwen3-Embedding-0.6B` + `RTX 5060 (8 GB)`，零外部 API 费用生产严格防穿越的另类因子。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/nlp_alpha_worker.py`（独立 GPU 子进程执行器：加载本地只读 `D:\Serendipity_models\Qwen3-Embedding-0.6B`（支持 `local_files_only=True` 零联网、可切换 CPU 轻量回退供离线单测），限制 CUDA 显存 `<= 6.0 GB`，支持 FP16/BF16 批量推理，结束后释放显存归零）
  - `v2/backend/app/quant_studio/nlp_alpha_factors.py`（只读流式读取 `imai_research_sina`、`cn_analyst_rating/report_rc`、`imai_news` 及 `imai_infolayer/news_security_link_scored`，**严格按 `available_date` 对齐交易日（遵循 ADR-14，绝不盘中穿越）**，产出 3 个标准另类日频因子并落盘 `quant_lake/factors/nlp_*/v1.parquet` 无缝登记进 Q1 因子库：
    1. **`nlp_report_sentiment_delta`（研报情绪变化）**：基于中英文金融正/负语义原型锚点与研报标题/摘要 Embedding 余弦差分计算单股情感极性得分，再求近 `20` 日相对前 `60` 日的情绪变化量；
    2. **`nlp_analyst_dispersion`（券商观点语义分歧度）**：对单股近 `30` 日不同机构研报 Embedding 计算两两余弦距离均值（衡量卖方共识分裂度）；
    3. **`nlp_news_novelty`（新闻信息新颖度）**：计算单股当日新闻 Embedding 与该股过去 `30` 日历史新闻质心向量的余弦距离 `1 - cos(e_t, mean(e_{t-30:t-1}))`（捕捉真正的新信息而非重复炒冷饭））
  - `v2/backend/tests/core/test_quant_nlp_alpha_q6d.py`
- 后端修改：`v2/backend/app/api/quant_studio.py`（新增 `GET /nlp-alpha/catalog`、`POST /nlp-alpha/build`）

**验收判据**：
- 离线合成文本单测（注入轻量确定性向量器，`0` 网络/`0` LLM）精确验证：`available_date` 严格防前视（T+1 发布文本不进入 T 日特征）、重复抄袭新闻新颖度接近 `0` 而全新题材新闻新颖度显著偏高、券商一致看多时分歧度低而多空对立时分歧度高；
- **本机 RTX 5060 + 本地 `D:\Serendipity_models\Qwen3-Embedding-0.6B` 实数冒烟**：对真实 `D:\数据\QDCData` 2026-01 单月研报/新闻样本执行独立 GPU 子进程离线推理，验证零联网、峰值显存 `< 4 GB`、结束后显存归零释放且成功产出标准 Parquet 因子面板。

---

### 包 Q6E · 方向 6：前沿因果数值 AI 升级（因果 HMM 择时 + 费后可微组合学习 DFL + Multi-Pod Bandit）

**目标**：在不引入任何难编译外部包的前提下，补齐三项业界前沿数值量化算法，并严格锁定因果无泄漏与 ADR-19 短样本门禁。

**目标新增与修改文件**：
- 后端新增：
  - `v2/backend/app/quant_studio/regime_hmm.py`（纯 NumPy/SciPy 实现多变量对角协方差 **Gaussian HMM（3–5 隐状态）**，输入市场日收益、实现波动率、成交额变化率与宽度指标；**绝对因果实现**：在交易日 `t` 仅使用 `<= t` 观测执行 Forward 递推输出过滤后验概率 `P(S_t | x_{1:t})`，严禁使用全区间 Viterbi 或 Backward Smoother；提供 `RegimeAwareFactorTimer` 根据各隐状态历史因果 IC 动态加权多因子，与规则版市场环境温度计互补）
  - `v2/backend/app/quant_studio/dfl_portfolio.py`（**Decision-Focused Learning 端到端费后可微组合学习**：基于宿主 PyTorch CUDA 在独立子进程运行，输入截面因子张量直接经 Softmax/Sparsemax 层输出受单票上限约束的可微组合权重 `w_t`，端到端最大化 `Differentiable Net Sharpe = E[r_net] / (Std[r_net] + ε)`，其中 `r_net = w_t^T r_{t+1} − c · ‖w_t − w_{t-1}‖₁`；强制走 Q4A `PurgedEmbargoSplitter` 防泄漏并强挂 ADR-19 短样本禁部署门禁）
  - `v2/backend/app/quant_studio/multipod_bandit.py`（**Multi-Pod 轻量因果 Contextual Bandit（EXP3-IX / 衰减 Ridge LinUCB）**动态风险预算微调器：根据市场状态上下文与各子策略截至 `t-1` 日的已实现净超额收益，严格因果微调子策略权重（设单日调仓平滑上限与单 Pod 权重上下限），仅作用于子策略风险预算，绝不直接选股）
  - `v2/backend/tests/core/test_quant_frontier_numerical_q6e.py`
- 后端修改：`v2/backend/app/quant_studio/multi_pod.py`（接入 `bandit_dynamic` 分配模式）、`v2/backend/app/api/quant_studio.py`（新增 `POST /regime/hmm-fit`、`POST /ml/train-dfl`、扩展 `/multipod/compose`）

**验收判据**：
- **因果截断铁证单测**：对 `regime_hmm.py` 与 `multipod_bandit.py` 分别在全区间与截断至 `T` 日数据上运行，`T` 日隐状态过滤概率与子策略预算权重 `max_abs_diff < 1e-9`（100% 证明零未来泄漏）；
- `dfl_portfolio.py` 单测验证增大换手惩罚 `c` 时模型输出的平均双边换手严格单调下降，且短样本（`< 250` 日）强制返回 `not_for_live_paper=True` 并在部署模拟盘接口返回 403；
- 本机 RTX 5060 跑通 1 轮 DFL 端到端冒烟，峰值显存 `< 4 GB` 且退出归零释放。

---

### 包 Q6F · 前端 Q6 集成、总验收、手册同步与打标 `v2.7-quant-ai`

**目标**：在不增加主界面视觉复杂度（维持 **6 个顶级 Tab 零新增**）的前提下，将全部 6 个 Q6 拓展方向优雅融入既有工作台并完成总验收收口。

**目标新增与修改文件**：
- 前端新增：
  - `v2/frontend/src/features/quant/CopilotPaperFactorDrawer.tsx`（挂入 Tab 1：粘贴论文/研报文本 → 脱敏 `slot_health` 状态 + 显式费用确认勾选 → 展示生成的 DSL/Python + 溯源卡 + 未来函数安检门结果 + 一键载入注册表）
  - `v2/frontend/src/features/quant/AlphaEvolvePanel.tsx`（挂入 Tab 1：假设驱动 LLM 因子演进会话、单步「推进 1 轮」按钮含费用确认与 `N/5` 轮次计步、Trial Counter 计数与候选人工采纳/淘汰）
  - `v2/frontend/src/features/quant/NlpAlphaPanel.tsx`（挂入 Tab 1：本地 RTX 5060 零费用金融 NLP 3 大另类因子触发与覆盖率/显存状态展示）
  - `v2/frontend/src/features/quant/CopilotPostmortemCard.tsx`（挂入 Tab 4/5/6：一键「AI 投委会诊断」显式费用确认 → 结构化风险点/调参建议卡 + 一键并入 Obsidian 纯剪贴板卡片）
- 前端修改：
  - `v2/frontend/src/features/quant/StrategyBuilderTab.tsx`（在 Black-Litterman 面板接入「从冻结情报草拟 Views」人工审阅表；在 AI 抽屉与 Multi-Pod 面板挂载 HMM 隐状态择时、DFL 费后可微学习与 Bandit 风险预算选项，带 ADR-19 短样本警示）
  - `v2/frontend/src/features/quant/{FactorRegistryTab,BacktestLabTab,AttributionAndOverfitTab,PaperTradingTab}.tsx`、`v2/frontend/src/api/quant.ts`、`v2/frontend/src/styles/quant.css`、`v2/frontend/src/utils/quantObsidianCard.ts`
- 文档同步：
  - 更新 [00-README.md](../00-README.md)、[02-data-layer-and-apis.md](../02-data-layer-and-apis.md)（核心表 `83` + 新增 `/api/v2/quant/*` 路由实证数）、[05-status-and-gaps.md](../05-status-and-gaps.md)、[closeout-ledger.md](closeout-ledger.md)、[modules/09-quant-studio.md](../modules/09-quant-studio.md)、[backlog/quant-studio.md](../backlog/quant-studio.md)（6 项状态更新为 `已落地 v2.7-quant-ai`）及 [AGENTS.md](../../../../AGENTS.md)（黄金标签列表补入 `v2.7-quant-ai`）。

**总验收判据（`v2.7-quant-ai`）**：
1. 后端全量核心回归：`C:\veighna_studio\python.exe -m pytest -m core -q --basetemp ../../_tmp/pytest-q6f` 100% 通过，AST 全仓扫描 `0` `datetime.utcnow()`，封存多 Agent 默认 `0` 导入 `0` 路由；
2. 前端构建：`npm run build`（`tsc -b && vite build`）零错误，主包 `index-*.js < 500 KB`，`QuantStudioView` 独立懒加载，`DataSourcesPanel.tsx` `0` `: any`，`features/quant/` 全部图表使用 `SVGRenderer`（`0 <canvas>`）；
3. 隔离双库 + 隔离 `quant_lake` 浏览器双主题总验收（mock LLM 严格 `llm_calls=0`）：验证 6 个顶级 Tab 零冗余、Paper-to-Factor 抽屉（含显式确认与未来函数拦截展示）、Alpha-Evolve 单步演进与人工采纳、本地 GPU NLP 另类因子目录、BL 冻结情报草案人工勾选、投委会 AI 诊断 + Obsidian 纯剪贴板复制、HMM 因果隐状态曲线（SVG）与 DFL/Bandit 短样本门禁全通；0 控制台错、0 HTTP 4xx/5xx、0 自动写盘 `D:/个人知识库`；关停临时进程并删净 `_tmp/quant-q6*`；
4. 经 QG9 对正式 `serendipity_app.sqlite` 幂等补齐 2 张副驾表并复验三库只读完整（`quick_check=ok`、新增表 0 测试行零污染）；全套手册内链 `broken=0`；在 `main` 创建附注里程碑标签 **`v2.7-quant-ai`**。

---

## 四、回滚规范

- 每包独立原子提交；Q6 全部 LLM 副驾、NLP 因子与前沿数值 AI 均以独立增量模块和 2 张轻量审计表挂载，任意开关关闭或模块回滚均**零影响 `v2.6-quant-frontier` 既有 Q1–Q5 全部核心主链**；
- 本地 `D:\Serendipity_models\Qwen3-Embedding-0.6B` 或外部 LLM 槽位不可用时，仅对应 Q6 入口返回明确脱敏提示，绝不阻塞主后端 `8703` 启动或影响其余非 AI 功能。

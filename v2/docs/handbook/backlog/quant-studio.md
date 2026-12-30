# 16 · 量化工作坊后续改良与拓展方向暂存池（Evolution Backlog）

> **文档角色**：专门用于**暂存、累积与梳理**「量化工作坊（`/?view=quant`）」在 `v2.6-quant-frontier` 全栈收官之后的后续改良想法、AI/NLP 拓展方向、数据与工程优化提案。  
> **维护约定**：
> 1. 顶部**「一、当前模块真实基线现状」**始终与 [05-status-and-gaps.md](../05-status-and-gaps.md) 及 [modules/09-quant-studio.md](../modules/09-quant-studio.md) 保持一致，不代替 `05` 记录施工流水；
> 2. 下方每条新增构想必须显式标注 **`[添加日期: YYYY-MM-DD]`** 与当前状态（`候选构想` / `评估中` / `已立项 SOP` / `已落地` / `暂缓`），便于长期演进追溯；
> 3. 任何拓展均须继续严守 [04 决议录](../04-decisions-and-glossary.md)（特别是 ADR-05 主观总分零污染、ADR-10 Obsidian 零自动写盘、ADR-16 与单 Agent 实验室零强耦合、ADR-18 未来函数硬拦截、ADR-19 短样本门禁）。

---

## 一、量化工作坊当前真实基线现状（截至 `2026-12-30` · 量化收官 `v2.7-quant-ai` / 平台现行 `v3.0-serendipity-os` + `E0–E7` / `V7` / `QU1–QU4` / `QD1–QD4` / `QR1–QR6` / `QF1–QF6` / `AE1–AE5` / `QH1–QH4`）

| 维度 | 当前已落地实态（权威索引见 [05-status-and-gaps.md](../05-status-and-gaps.md)） |
| :--- | :--- |
| **里程碑与架构** | **Q1–Q6 全部 27 包（`Q1A–Q6F`）已收官并打标 `v2.7-quant-ai`**，并于 `v3.0-serendipity-os` 及后续 `E3/E7`、`QU1–QU4`、`QD1–QD4`、`QR1–QR6`、`QF1–QF6`、Multi-Pod 全栈对齐（因果滚动回测/原生 2D 扫参/Walk-Forward/股票+ETF 混合模拟盘与 AI 复盘）、实证方差 DSR（下限 `0.08`）、`AE1–AE5` 与 **`QH1–QH4` 五形态多态契约/防竞态/透明降级加固** 演进为 **26 个开箱 PIT 因子**（8 风格 + 6 独门 + 12 全正向经典，含四类角色分层与 0-LLM 固化档案）+ 一键全维度体检与赛马 + 183 维防换皮正交照妖镜 + 排座次/`factor_gates` 排雷双槽 + 5 合 1 严格因果择时 + Adaptive Verdict v2 双轨客观评价与 A 股 10 年历史剧本档案馆；`/api/v2/quant/*` 共 **`102` 条**活跃路由（全站 **`397`** 条）；`serendipity_app.sqlite` 含 **20 张 `quant_*` 表**（核心表 `89` 张），`qdc_market.sqlite` 保持 `0` 量化膨胀表 |
| **前端工作台（`/?view=quant`）** | 独立懒加载（主包 `406.22 kB < 500 KB`、`QuantStudioView = 473.06 kB`、`0 ': any'`），维持 **6 个顶级 Tab 零冗余**，全面接入 `useLatestAsync.ts`（`useRequestGuard` 防竞态）、后端 `capabilities` 能力驱动与 `degraded_warnings` 降级提示条，量化内容区 **`0 <canvas>`（全 SVGRenderer）** |
| **已具备的数值 AI 能力** | ① 表格金融 ML：Rolling/Expanding + `PurgedEmbargoSplitter` + Ridge/Lasso/LightGBM（含 LambdaRank & 自定义 RankIC 早停）+ `SHAP` 漂移归因；② 本机 **RTX 5060 (8 GB) CUDA** 深度学习：`CrossSectionMLP` / `StockSeqGRU` / `StockSeqTransformer` / `IndustryChainGAT`；③ 受限算子树 GP 符号回归挖因子；④ **Q6E 前沿因果数值 AI**：纯 NumPy 因果前向滤波 Gaussian HMM（零 Viterbi/Smoother）、PyTorch 端到端费后可微组合学习 DFL（Net-Sharpe）、Multi-Pod 因果 EXP3-IX / 衰减 LinUCB Bandit 风险预算微调 |
| **已具备的生成式 LLM 副驾与本地 GPU NLP 能力** | ① **Q6A–Q6C + `QF3/QF5` 六项受控 LLM 副驾**（AI 因子档案师、AI 策略架构师、Paper-to-Factor 一条龙 `draft` 入库、投委会诊断附结构化 `suggested_config_patch` 一键改版、Alpha-Evolve、冻结情报→BL 草案；全部接入 DPAPI UI 凭证池、强制 `confirm_paid_llm=true`、402/429 主备切槽 + `slot_health` 脱敏联动、全量审计落 `quant_copilot_run_v1`、自动化测试严格 `llm_calls=0`）；② **Q6D 本地 RTX 5060 零 Token 费用金融 NLP 工厂**（`Qwen3-Embedding-0.6B`） |
| **数据跨度与已验范围** | 离线回归 `pytest -m core` **`344/344`** 全绿（含 `QH3` 4 形态全链路串联、AST 反静默门禁与 `SV1`/`e1287f4`/`f6285c4` 新增单测）；`quant_lake/pit_panels/` 已扩展至 **`2017–2026` 10 年（`2,424` 交易日 / `10,879,828` 行 / `1.96 GB`）** + 8 大风格 10 年缓存 + `regime_archive_user.json`；正式库只读冒烟 + `cleanup_quant_test_runs.py --dry-run` + 隔离双库双主题多视口真浏览器总验收全通；重启 `8703/5173` 后正式在线服务目视态标为 **`未核实`** |

---

## 二、后续改良与拓展方向暂存池（按添加日期累积）

### 批次 `2026-12-14`：量化 AI 副驾（Quant Copilot）与本地 RTX 5060 金融 NLP 拓展方向（已按 [16 · Phase Q6 SOP](../milestones/16-quant-studio-q6-ai-copilot-and-nlp-sop.md) 全栈落地并打标 `v2.7-quant-ai`）

> **批次说明**：面向“持续从付费因子库、卖方研报与顶刊论文导入真实因子/策略”的核心使用场景，引入**独立于单 Agent 实验室、确定性受控、按需确认（`confirm_paid_llm=true`）**的 AI 副驾、基于本地 `D:\Serendipity_models\Qwen3-Embedding-0.6B` 的零 API 成本 GPU NLP 特征工坊，以及前沿因果数值 AI 升级。

#### A. 生成式 LLM 量化副驾（复用 DeepSeek/Qwen 路由与 `slot_health`，确定性安检门兜底）

1. **`[添加日期: 2026-12-14]` 论文 / 研报 → 因子与策略自动编译器（Paper-to-Factor Copilot）** · *状态：`已落地 v2.7-quant-ai（包 Q6A + Q6F）`*
   - **目标痛点**：人工阅读学术论文、金工研报或付费因子说明后，手工将其转写为 60+ 算子 DSL / `BaseFactor` Python 代码并填写论文溯源元数据卡耗时高。
   - **设计思路**：在 Tab 1「+ 注册新因子」抽屉新增「AI 从论文/公式生成草稿」入口（显式 `confirm_paid_llm=true`）；将真实 `dsl_engine` 算子表与 `QDCData` 414 列原生字段字典作为上下文喂给 LLM，输出 **DSL 表达式或 Python 代码 + 经济学假设 + 论文溯源卡草案**；随后强制串过现有 **AST 安全预检 + 截断微扰未来函数安检门 + 单因子试算**（若出现语法/字段错误可限次 1–2 轮自动修复），**绝不绕过安检门直接转正**。

2. **`[添加日期: 2026-12-14]` 回测 / 归因 / 模拟盘「一键投委会诊断医生」（Quant Post-Mortem Analyst）** · *状态：`已落地 v2.7-quant-ai（包 Q6B + Q6F）`*
   - **目标痛点**：Tab 4/5/6 产出净值、Lite-Barra 8 风格、Brinson、DSR/PBO、受阻委托、容量曲线与 Implementation Shortfall 十余项指标，人工逐项定位隐性风格赌博或执行瓶颈较费时。
   - **设计思路**：仅抽取精炼后的结构化摘要指标 JSON（不传原始大表，单次成本极低）送入 LLM，按投委会风格输出诊断备忘录（例如指出小盘暴露过高、跌停受阻集中、换手吞噬超额等具体参数收紧建议），并支持一键并入 Obsidian 研报卡片。

3. **`[添加日期: 2026-12-14]` 假设驱动的 LLM 因子演进闭环（轻量版 Alpha-GPT / RD-Agent）** · *状态：`已落地 v2.7-quant-ai（包 Q6C + Q6F）`*
   - **目标痛点**：Q4 现有的受限 GP 符号回归偏向无语义随机搜索，易产出缺乏金融可解释性的过拟合组合。
   - **设计思路**：构建「经济学假设 → LLM 构造可读 DSL 因子 → 确定性引擎跑单因子检验与库内相关性去重 → 把 IC/换手/市场状态切片结果反馈给 LLM → 提出针对性改进假设」的单步推进闭环；仅由用户手动点击「推进 1 轮」（设轮次上限），且每轮强制计入不可删 `quant_trial_ledger_v1` 防过拟合。

4. **`[添加日期: 2026-12-14]` 冻结情报 → Black-Litterman 主观观点草案器（Serendipity 特色联动）** · *状态：`已落地 v2.7-quant-ai（包 Q6B + Q6F）`*
   - **目标痛点**：Q3 已具备 Black-Litterman 求解器，但手工把左翼近期冻结新闻与领域景气度整理成 `(P, Q, Ω)` 观点矩阵仍有一定操作门槛。
   - **设计思路**：在 Tab 3 Black-Litterman 面板增加「从近期冻结情报草拟 Views」按钮，由 LLM 汇总带原文引用的行业/主题相对强弱观点草案，**必须经用户人工审阅、修改置信度并勾选确认后**方可注入优化器权重计算（严守 ADR-05，绝不反改主观总分）。

#### B. 本地 RTX 5060 零 API 费用的金融文本 NLP 与前沿数值 AI

5. **`[添加日期: 2026-12-14]` 本地 GPU 金融文本另类因子工厂（`Qwen3-Embedding-0.6B` 本地零费用推理）** · *状态：`已落地 v2.7-quant-ai（包 Q6D + Q6F）`*
   - **已有原料优势**：`D:\数据\QDCData` 已存有 `imai_research_sina`（6.9 万篇研报全文）、`imai_news`（98 万条新闻）、`cn_analyst_rating/report_rc`（12 万条研报标题），且本地已部署 `D:\Serendipity_models\Qwen3-Embedding-0.6B` + 宿主 `torch 2.13.0+cu130` + `sentence-transformers 6.1.0` + 本机 **RTX 5060 (8 GB)**（零联网、0 Token 费用）。
   - **设计思路**：完全离线本地 GPU 批处理提取三类严格防穿越（按 `available_date` 对齐）另类因子并落盘 `quant_lake/factors/`：① **研报情绪变化（Sentiment Delta）**；② **券商观点语义分歧度（Embedding 离散度）**；③ **新闻信息新颖度（与过去 30 日新闻向量的余弦距离）**。

6. **`[添加日期: 2026-12-14]` 前沿因果数值 AI 升级（因果 HMM / DFL / Multi-Pod Bandit）** · *状态：`已落地 v2.7-quant-ai（包 Q6E + Q6F · 受 ADR-19 短样本门禁守护）`*
   - **包含方向**：① **纯 NumPy/SciPy 因果前向滤波 HMM 市场状态识别与因子动态择时**（严禁使用 Viterbi/Smoother，与规则版市场温度计互补）；② **端到端费后可微组合学习（Decision-Focused Learning）**（PyTorch CUDA 直接优化 `Sharpe Loss − 换手冲击惩罚`）；③ **Multi-Pod 轻量 Contextual Bandit 动态风险预算微调**（仅限多策略间风险预算，不直接选个股）。

#### C. 明确排除红线（长期不纳入的方向）

- **`[添加日期: 2026-12-14]` 禁止事项备案**：
  1. 绝不让 LLM 直接对个股未来涨跌做黑盒预测（存在严重预训练语料时间穿越 Look-Ahead Bias）；
  2. 绝不做无人值守全自动 AI 挖因子并自动上架模拟盘（会极大放大多重检验过拟合）；
  3. 绝不将量化 AI 副驾强耦合入「单 Agent 研究实验室」（保持单 Agent 专注抽象开放探索的独立稳定性）。

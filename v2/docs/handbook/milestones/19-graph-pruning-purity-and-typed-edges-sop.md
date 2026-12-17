# 19 · 第九阶段施工 SOP：全局图谱建边预剪枝、业务纯度权重与结构化边角色升级（包 `K0–K2` → `v2.10-graph-quant-ready`）

> **文档角色**：第九阶段「图谱低成本扩域与量化传导就绪（包 `K0–K2`）」精悍施工与验收 SOP（已获用户拍板选项 A：三项能力一次打通）。  
> **建立日期**：2026-12-18（基于 `v2.9-domain-graph-pro` 源码与 `serendipity_app.sqlite` `3,410` 唯一缓存对零 LLM 离线基准实测）  
> **实时进度与逐包验收流水**：施工完成后仅记入 [05-status-and-gaps.md](../05-status-and-gaps.md) 与 [closeout-ledger.md](closeout-ledger.md)，本 SOP 不堆叠日期流水。

---

## 一、核心目标与离线实证依据

在 `v2.9-domain-graph-pro` 完成领域作战图与全局对象百科的基础上，一次性补齐图谱向“10+ 领域低成本扩展”与“量化工作坊传导因子化”演进所需的 3 项底座能力：

1. **全局建边分治预剪枝（`0` LLM 成本，不破坏历史缓存）**：
   - 基于正式库 `3,410` 个历史实判对象对（`198` 正例 / `3,212` 负例）零 LLM 离线实测：同领域对成边率 `17.2%`（`137/795`），跨领域/未绑定对仅 `2.3%`（`61/2,615`）；采用 **「同领域全保留 + 跨领域 `object_facet_embedding_v2` `max_cos >= 0.50`」** 策略，即便在高度耦合的两近亲领域上也能以 **`99.0%` 总召回率（196/198）** 削减 **`53.6%`** 跨领域候选对（扩至跨行业多领域后削减率可达 `80%–90%+`）。
   - **严格保留 `object_relation_proposal_v1.json` 原样不动**，确保 `object_relation_build_v2` 已有 `3,539` 条单对缓存 100% 有效、0 缓存失效；被剪枝跳过的跨领域对**绝不写入永久负缓存**，未来对象划入同领域或更新母画像时自动重新判边。
2. **领域产业链「公司业务纯度权重（`exposure_weight`）」**：
   - 在 `config/chains/<domain>.json` 节点上新增向后兼容的可选同级字段 `stock_weights`（不改动 `stocks.a_share` 结构，缺省自动按 `1.0` 兼容），提供三档快捷档位（**核心 `1.0` / 兼营 `0.5` / 概念 `0.2`**）及 `0.05..1.0` 连续值；
   - 贯通可视化树形编辑、Diff 预览、领域实时热力（「等权 / 纯度加权」切换）与量化股票池一键导出（支持 `min_exposure_weight` 过滤蹭概念股）。
3. **全局图谱「上下游角色类型（`role_type` / `polarity` / `lag`）」与量化扩散矩阵**：
   - 为 `NetworkEdge` 增加可选结构化字段 `role_type`（`demand_pull` / `cost_input` / `substitute` / `bottleneck` / `company_exposure` / `other`）、`polarity`（`1 / -1 / 0`）与 `lag`（`intraday_theme / short_1_5d / fundamental_quarter`），100% 兼容现有 `matching_network_snapshot_v2` `rev=3`；
   - 通过独立轻量补标合约（`object_edge_role_classify_v1.json`，绑定 DeepSeek 官方单槽无 fallback + `confirm_paid_llm=true` 门禁）实现“不重跑历史 214 批全量建边、仅针对未标注边按批补标并复用已标注 `edge_id`”，同时提供只读量化扩散邻接矩阵 API（`GET /api/v2/object-graph/diffusion-matrix`）与前端对象全景角色徽章。

---

## 二、不可触碰的工程红线

1. **0 新增数据库表、0 破坏历史缓存**：`v2/db/schema_app_core.sql` 维持 **`84`** 张核心表，永不执行 `DROP TABLE`；**禁止修改 `v2/backend/app/llm/prompts/object_relation_proposal_v1.json`**，防止触发 `relation_cache_changed` 使历史 `3,539` 条缓存失效；全站活跃路由净增 **2 条**（`314 -> 316`，`object_graph.py` `24 -> 26`）；封存多 Agent 保持 `0` 导入 `0` 挂载。
2. **只读源与双库隔离**：本程全程 **`llm_calls=0`**，不对正式三库（`D:\数据\QDCData`、`data/serendipity_v2.db`、`D:\数据\SerendipityDATAbase\{qdc_market,serendipity_app}.sqlite`）做任何写操作；所有单测与浏览器验收均在 `_tmp/<tag>/` 隔离副本完成并在提交前删净。存量 `196` 条正式边的真 DeepSeek 补标留作显式人工关口（需用户后续确认 `confirm_paid_llm=true` 后触发）。
3. **LLM 路由与费用红线**：新增 `object_edge_role_classify_v1` 仅配置 DeepSeek 官方槽位（`deepseek-flash` / `deepseek_flash`，无 fallback），接入 `slot_health` 脱敏上报；`POST /api/v2/object-graph/edges/classify-roles` 在 `mode="llm"` 且未传 `confirm_paid_llm=true` 时强制返回 `HTTP 403`（`llm_calls=0`）；严禁读取或打印 `.env`。
4. **代码与前端红线**：严禁 `datetime.utcnow()`；新增及修改前端文件 `0 ': any'`、`0 <canvas>`、主包 `index-*.js < 500 KB`、双主题与 `prefers-reduced-motion` 完整适配；不碰研究 `.venv`、`tmp_pdf2.txt`、`D:\个人知识库` 及既有 10 个黄金标签；不引入新 pip 或 npm 重型依赖。

---

## 三、分包施工蓝图（3 个原子包：`K0–K2`）

### 包 `K0` · 全局建边分治预剪枝 + 领域公司业务纯度权重后端（`0` LLM）
- **关键改动**：
  1. **全局建边分治预剪枝（`v2/backend/app/object_graph/relations.py` + `workflow.py`）**：
     - 在 `workflow.py` 调用 `propose_relations(...)` 前，本地汇总 `domain_members`（来自 `domain_node_binding_v2` 活跃绑定对象 + 本领域 `config/chains/<id>.json` 挂靠的 `terminal=True` 公司对象）与 `object_vectors`（只读 `object_facet_embedding_v2` 归一化分面向量矩阵，由前一步 `index_profile()` 保证就绪）；
     - `propose_relations(profiles, nodes, *, domain_members=None, object_vectors=None, cross_domain_min_cosine=0.50)` 保持原参数完全向后兼容：
       - 已命中 `accepted` 单对缓存或双 `terminal=True` → 按原逻辑跳过；
       - **同领域对**（两对象存在任意共同 `domain_id`）→ **100% 放行**；
       - **跨领域 / 未绑定对** → 任一方缺向量时保守放行；双方均有向量时算 `max_cos = float((vecs[left] @ vecs[right].T).max())`，`< cross_domain_min_cosine` 直接跳过且**不写入 `object_relation_build_v2`**；
     - 返回值补充可观测字段 `pruning_stats`（`same_domain_kept`、`cross_domain_kept`、`cross_domain_pruned`、`missing_vector_kept`、`threshold`）。
  2. **领域公司业务纯度权重（`v2/backend/app/domains/editor_service.py`、`chain_heatmap.py`、`api/domains.py`）**：
     - 标准化节点可选字段 `stock_weights: dict[str, {tier: 'core'|'partial'|'concept', weight: float(0.05..1.0), basis?: str}]`，缺省按 `weight=1.0, tier='core'` 向后兼容；不改变 `stocks.a_share` 结构；
     - `editor_service.py`：`config/raw` 节点树透传 `stock_weights`，`config/diff` 识别纯度权重增删改并在 Diff 摘要中输出 `weight_changes`；
     - `chain_heatmap.py`：每个产业链节点除保留等权中位数外，新增纯度加权指标 `weighted_pct_1d`、`weighted_pct_5d`、`weighted_pct_20d`、`weighted_net_inflow_1d`、`weighted_net_inflow_5d` 及成分股明细中的 `exposure_weight` / `exposure_tier`（局部缺失仍严格遵循 ADR-02 返 `null` 不填 0）；
     - `api/domains.py`：向量化股票池导出 / 领域股池查询支持可选参数 `min_exposure_weight: float | None = None` 过滤低纯度概念股。
- **验收标准**：`pytest -m core` 全绿；`object_relation_proposal_v1.json` 0 字节改动；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `K1` · 全局图谱边角色类型、轻量补标引擎与量化扩散矩阵 API（`+2` 路由 `314 -> 316`）
- **关键改动**：
  1. **边结构向后兼容升级（`v2/backend/app/object_graph/network.py`）**：
     - 在 `NetworkEdge` 上新增 3 个可选字段（均默认 `None`，严保历史 `rev=3` 快照校验与读取 100% 兼容）：
       - `role_type: Literal['demand_pull', 'cost_input', 'substitute', 'bottleneck', 'company_exposure', 'other'] | None = None`
       - `polarity: Literal[-1, 0, 1] | None = None`
       - `lag: Literal['intraday_theme', 'short_1_5d', 'fundamental_quarter'] | None = None`
     - `workflow.py` 发布新快照时，若某 `edge['id']` 在上一版 `matching_network_snapshot_v2` 中已有 `role_type/polarity/lag`，自动继承复用（`0` LLM 重复标注）。
  2. **独立轻量补标合约与服务（`v2/backend/app/llm/prompts/object_edge_role_classify_v1.json` + `config/llm_routing.yaml` + `v2/backend/app/object_graph/edge_enrichment.py`）**：
     - 在 `config/llm_routing.yaml` 中将 `object_edge_role_classify_v1` 绑定至 DeepSeek 官方单槽（`deepseek-flash` / `deepseek_flash`，无 fallback）并写入 `key_slots.deepseek_flash.task_types`；
     - `edge_enrichment.py` 支持两种模式：
       - `mode="heuristic"`（**`0` LLM**）：基于 `kind`（`company -> company_exposure/+1`）及 `mechanism/condition` 关键词规则给出确定性基线分类；
       - `mode="llm"`（需显式 `confirm_paid_llm=true`）：仅把最新快照中尚未标注（或强制重标）的边按每批 `20` 条送 DeepSeek 官方槽位分类，接入 `slot_health` 脱敏上报，并在隔离/确认后重发布 `matching_network_snapshot_v2`；
     - 在 `catalog_service.py` 对象全景一跳邻居列表中透传每条边的 `role_type / polarity / lag`。
  3. **新增 2 条路由（`v2/backend/app/api/object_graph.py`，`24 -> 26`，全站 `314 -> 316`）**：
     - `POST /api/v2/object-graph/edges/classify-roles`（参数 `mode: 'heuristic' | 'llm' = 'heuristic'`、`confirm_paid_llm: bool = False`、`dry_run: bool = True`、`only_unclassified: bool = True`；`mode='llm'` 且未确认返 `HTTP 403`）；
     - `GET /api/v2/object-graph/diffusion-matrix`（纯只读 `llm_calls=0`，可选 `domain_id`、`min_exposure_weight`，输出标准化节点清单、带 `role_type / polarity / lag` 的有向传导边与带 `exposure_weight / tier` 的公司暴露映射，直接供量化工作坊构建产业链扩散因子）。
  4. **核心单测（`v2/backend/tests/core/test_graph_quant_ready.py`）**：全面覆盖同领域放行/跨领域剪枝与无负缓存、缺向量兜底、纯度权重加权热力与 Diff 与股票池过滤、`NetworkEdge` 向后兼容、`classify-roles` 403 门禁与 `heuristic` 0-LLM 路径、`diffusion-matrix` 只读输出及 `llm_routing.yaml` 单槽核验。
- **验收标准**：`pytest -m core` 全绿；全站活跃路由精确 **`316`** 条（`object_graph.py = 26`）；封存多 Agent `0` 加载；`0` `datetime.utcnow()`；`llm_calls=0`。

---

### 包 `K2` · 前端纯度权重与边角色徽章联动、隔离双主题总验收、手册同步与打标 `v2.10-graph-quant-ready`
- **关键改动**：
  1. **前端强类型与组件升级（`0 ': any'`、`0 <canvas>`）**：
     - `v2/frontend/src/api/domains.ts` + `api/client.ts`：补齐 `stock_weights`、纯度加权热力字段、`role_type/polarity/lag` 及 `classify-roles` / `diffusion-matrix` 严格 TypeScript 类型；
     - `ChainTreeEditor.tsx`：在每个节点映射股旁增加轻量三档纯度选择器（**核心 `1.0` / 兼营 `0.5` / 概念 `0.2`** + 连续值微调），保存与 Diff 预览完整联动；
     - `ChainHeatmapPanel.tsx` + `DomainResearchView.tsx`：热力图右上角新增 **「等权 / 纯度加权」** 切换按钮，并在一键导入量化股票池时提供 **最低纯度门槛** 过滤选项（如 `>= 0.5`）；
     - `ObjectGraphExplorerTab.tsx` + `DomainNodeDetailDrawer.tsx`：在对象全景一跳传导邻居列表上按 `role_type / polarity / lag` 渲染清晰的语义色标徽章（如需求拉动 `+1` 绿、成本挤压 `-1` 橙红、技术替代 `-1` 紫、瓶颈配套 `+1` 蓝），无标注老边优雅显示「待补标」中性胶囊。
  2. **全量离线回归与前端构建**：
     - `v2/backend` 独跑 `C:\veighna_studio\python.exe -m pytest -m core -q --basetemp ../../_tmp/pytest-k2`（跑完即删 `_tmp/pytest-k2`），核验全绿、`316` 活跃路由、`84` 核心表、`0` `datetime.utcnow()`、`object_relation_proposal_v1.json` 零改动；
     - `v2/frontend` 执行 `npm run build` 零错、主包 `index-*.js < 500 KB`、`0 ': any'`、`0 <canvas>`。
  3. **隔离双库 × 双主题真浏览器总验收**：
     - 复制双库至 `_tmp/graph-k2/` 起隔离端口（如后端 `18763`、前端 `15213`，`SERENDIPITY_SKIP_DOTENV=1`，`llm_calls=0`），在 `dark` 与 `light` 双主题下验收：① 热力图「等权 / 纯度加权」切换正常；② 树形编辑器修改个股纯度权重并拉出含 `weight_changes` 的 Diff（不污染原磁盘）；③ 全局对象百科全景抽屉正常显示边角色徽章与 `diffusion-matrix` 接口返回正确；④ 隔离库上调用 `POST /api/v2/object-graph/edges/classify-roles` 验证 `mode="llm"` 未确认返 `403`、`mode="heuristic"` 0-LLM 成功；⑤ 全程 `0` 控制台错、`0` HTTP >= 400（预期 403 门禁测试除外）、`0 <canvas>`；验收后关停并删净 `_tmp/graph-k2/`。
  4. **三库只读核验、全手册同步与打标**：
     - 只读核验正式三库 0 变更（`serendipity_app.sqlite` `165` 表 `quick_check=ok`、`qdc_market.sqlite` `21` 表 `quick_check=ok`、`data/serendipity_v2.db` 零变更）；
     - 按 `serendipity-handbook-sync` 同步 `00/02/04/05/06/modules/02-domain-and-graph.md/milestones/closeout-ledger.md` 与 `AGENTS.md`（追加 `v2.10-graph-quant-ready` 至黄金标签清单），校验全套 **31 份**手册相对内链 `broken=0, abs_file=0`；
     - 按 `K0`、`K1`、`K2` 原子提交并在 `main` 打附注里程碑标签 **`v2.10-graph-quant-ready`**。

---

## 四、建议 `/goal` 单程执行规划

| 程次 | 包含分包 | 核心交付物 | 验收闭环 |
| :--- | :--- | :--- | :--- |
| **单程全量** | **`K0` + `K1` + `K2`** | 同领域全保留 + 跨领域 `0.50` 向量预剪枝（不破旧缓存）+ 节点 `stock_weights` 纯度权重与加权热力/选股过滤 + `NetworkEdge` 角色类型/轻量补标/量化扩散矩阵 2 路由 + 前端联动 + 隔离双主题总验收 + 31 份手册同步并打标 **`v2.10-graph-quant-ready`** | `pytest -m core` 全绿 + `316` 路由 + `npm run build < 500 KB` + 双主题浏览器验收 + 三库 0 写入核验 + 31 份手册 `broken=0` + 打标 |

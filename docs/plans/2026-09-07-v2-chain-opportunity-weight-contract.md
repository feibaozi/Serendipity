# V2 产业链机会评分权重统一实施计划

**目标：** 让产业链机会评分读取领域级 V2 权重，并让日常评分、聚合评分、历史重算和解释层保持同一口径。

**架构：** 复用现有评分权重解析器和 `source_quality` 审计字段，在领域 YAML 增加唯一的 `chain_opportunity_v1` 区块。评分结果继续写入现有 `chain_opportunity_snapshot_v2`，不新增事实表、不复制历史数据。

**技术栈：** Python、FastAPI、SQLite、PyYAML、React、TypeScript、Vite。

---

### Task 1: 固化配置契约

**文件：**
- 修改：`v2/backend/app/domains/configuration.py`
- 修改：`core/llm/prompts/domain_wizard.py`
- 修改：`config/domains/_template.yaml` 及现有领域 YAML
- 测试：`v2/backend/tests/test_domain_configuration.py`

新增 `chain_opportunity_v1` 六个标准因子：`bottleneck_strength`、`profit_transmission`、`price_elasticity`、`substitution_space`、`a_share_mapping`、`catalyst_distance`。新领域必须校验因子完整、非负、权重和接近 1.0。

### Task 2: 接通节点评分和父节点聚合

**文件：**
- 修改：`v2/backend/app/themes/opportunities.py`
- 测试：`v2/backend/tests/test_chain_opportunities.py`

节点评分和父节点聚合都读取同一组解析后的权重，并将权重来源、配置区块、应用因子写入 `source_quality`；公式由实际权重生成。

### Task 3: 接通历史链路

**文件：**
- 修改：`v2/backend/app/themes/historical_chain_recompute.py`
- 修改：`v2/backend/app/signals/historical_linkage_recompute.py`
- 测试：现有历史链路和产业链机会专项测试

历史重算与历史联动只读取目标领域的配置，不读取当前日期数据，不改变已有快照表结构。

### Task 4: 解释层与验证

**文件：**
- 修改：`v2/frontend/src/main.tsx`
- 测试：React/Vite 构建、真实领域 API 烟测

产业链机会评分面板显示公式、因子贡献、权重来源和配置区块。验证修改一个配置权重后，分数与贡献可解释变化；旧版评分和个股评分保持不变。

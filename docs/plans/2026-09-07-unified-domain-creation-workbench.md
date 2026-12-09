# V2 统一领域创建工作台实施计划

> **For Codex:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 让主动创建和反向发现两条路径分别在原入口页面内完成领域配置，同时共用一套结构化输入、LLM 生成、产业链映射校验、质量闸门和正式保存流程。

**Architecture:** 前端保留两个独立入口：`领域题材 -> 领域配置` 和 `数据源 -> 异动雷达`。反向候选通过页面内状态切换展开领域配置区，不发生路由跳转。后端建立一个统一的领域创建服务，接收来源上下文、结构化研究偏好和用户补充说明，生成同一套 YAML + Chain JSON；反向路径的异动证据只作为不可变来源事实写入 `origin`，不改变正式领域的数据结构。

**Tech Stack:** React, TypeScript, Vite, FastAPI, Pydantic, SQLite, PyYAML, 现有 LLM Router、现有领域配置质量校验器和产业链标准校验器。

---

## 1. 已确认的产品边界

### 1.1 页面边界

| 路径 | 页面入口 | 页面内完成的内容 | 禁止行为 |
|---|---|---|---|
| 主动创建 | `领域题材 -> 领域配置` | 研究偏好、LLM 讨论、产业链生成、映射校验、保存、初始化提示 | 不跳转到数据源或系统管理 |
| 反向发现 | `数据源 -> 异动雷达` | 异动审阅、候选确认、研究偏好、LLM 讨论、产业链生成、映射校验、保存、初始化提示 | 不跳转到领域题材或系统管理 |

“同一套流程”指后端创建标准和质量闸门一致；“同一页面”指每条路径都在自己的入口页内完成，不指把两个入口合成一个页面。

### 1.2 对象边界

```text
异动板块快照
    -> 反向候选草稿
    -> 候选通过
    -> 异动雷达页内的领域配置状态
    -> 统一领域创建服务
    -> YAML + Chain JSON 校验
    -> 正式领域保存

用户描述
    -> 领域配置页内的结构化配置状态
    -> 统一领域创建服务
    -> YAML + Chain JSON 校验
    -> 正式领域保存
```

候选不是正式领域。候选通过只代表用户同意把异动证据带入创建流程；只有正式校验通过并点击保存后，才写入领域配置。

### 1.3 不在本次施工范围

- 不改题材评分、资金行为分、产业链机会分和动作信号的计算口径。
- 不新增机器学习调参。
- 不把异动雷达改成自动创建正式领域。
- 不把异动雷达的来源事实改写成 LLM 的主观事实。
- 不新增独立测试数据库。
- 不保留旧的跨页领域配置跳转逻辑；替换完成后删除过时入口。

## 2. 统一领域创建对象模型

### 2.1 创建会话对象

创建会话是页面级状态对象，不单独新增持久化表。页面刷新后草稿可以丢失，正式 YAML、Chain JSON、候选治理记录和初始化任务仍按现有规则持久化。

```text
DomainCreationSession
├── mode                  direct | reverse_discovery
├── origin                来源元数据
├── source_facts          只读来源事实，反向路径必有
├── research_preferences  结构化研究偏好
├── user_context          用户补充说明
├── domain_id             领域 ID
├── domain_yaml           YAML 草稿
├── chain_json            标准产业链 JSON 草稿
├── validation             最近一次校验结果
├── generation_status     idle | generating | generated | blocked | saved
└── initialization_status 保存后读取的初始化状态
```

### 2.2 来源对象

主动创建：

```json
{
  "type": "direct_creation"
}
```

反向发现：

```json
{
  "type": "reverse_discovery",
  "candidate_id": "mdc-...",
  "trigger_date": "2026-08-13",
  "source_snapshot_ids": ["sector-snapshot-..."],
  "source_sector_ids": ["..."],
  "source_universe_scope_id": "..."
}
```

反向来源对象由服务端根据 `candidate_id` 读取。前端只提交候选 ID，不提交可修改的异动分、资金分、证据和板块成员，防止来源事实被篡改。

### 2.3 结构化研究偏好

这些字段代替重复的固定追问。用户可以一次选择，也可以通过自由文本补充；选择结果会随 LLM 请求发送，并写入最终领域 YAML 的 `research_preferences`。

| 字段 | 允许值 | 作用 | 是否影响质量闸门 |
|---|---|---|---|
| `investment_horizon` | `short` / `medium` / `long` / `mixed` | 决定研究窗口、简报重点和后续复盘偏好 | 否 |
| `horizon_days` | 5、10、20、30、60、90 的非空子集 | 表示用户关注的收益和观察周期 | 否 |
| `tracking_mode` | `event_driven` / `trend` / `mixed` | 影响题材阶段和催化事件的排序重点 | 否 |
| `market_scope` | `a_share` / `a_share_overseas` / `a_share_overseas_commodity_macro` | 决定是否要求海外、商品和宏观参考 | 否 |
| `focus_factors` | `policy`、`supply_demand`、`price`、`technology`、`capex`、`exports`、`capital` | 设定研究证据优先级 | 否 |
| `research_purpose` | `theme_discovery`、`project_tracking`、`chain_analysis` | 设定页面输出重点 | 否 |
| `chain_scope` | `full_chain` / `focus_chain` / `reverse_expansion` | 决定产业链展开范围 | 影响生成范围，不降低质量要求 |
| `mapping_preference` | `a_share_first` / `include_reference` | 决定 A 股映射与非 A 股参考的排序 | 否 |

硬性结构规则继续固定：领域 ID、Chain ID、`layers`、根节点、一级子链、细分环节、代码+公司名称成对映射、合法 `mapping_scope` 和供给数据字段不能由用户偏好放宽。

### 2.4 最终标准输出

主动和反向最终都使用同一套领域 YAML 和产业链 JSON。

领域 YAML 至少包含：

```yaml
domain:
  id: example_domain
  name: 示例领域
research_preferences:
  investment_horizon: mixed
  horizon_days: [5, 10, 20]
  tracking_mode: mixed
  market_scope: a_share
  focus_factors: [policy, supply_demand, capital]
  research_purpose: chain_analysis
  chain_scope: full_chain
  mapping_preference: a_share_first
origin:
  type: direct_creation
history:
  effective_from: 2026-09-07
  config_version: domain_config_v2
  chain_version: chain_schema_v2
chains:
  - chain_id: example_domain
    file: chains/example_domain.json
```

反向路径只将 `origin.type` 和来源字段替换为 `reverse_discovery`，不生成另一套 YAML 或 JSON 版本。

产业链 JSON 继续使用：1 个 `layer: 0` 根节点、至少 5 个 `layer: 1` 子链、至少 20 个 `layer: 2` 细分环节、标准父子关系、合法映射范围，以及成对的六位 A 股代码和公司名称。

## 3. 页面交互设计

### 3.1 主动创建页

文件：`v2/frontend/src/components/DomainConfigPanel.tsx`

改造为四个连续区块：

1. **领域身份**：领域名称、领域 ID、创建来源固定为主动创建。
2. **研究偏好**：用单选、复选、多选和周期按钮完成结构化配置；不再强迫用户逐条回答固定问题。
3. **LLM 生成区**：用户可补充说明；点击“根据配置生成领域草稿”后一次发送结构化偏好、用户描述和标准要求。
4. **结果与验收区**：YAML、产业链 JSON、A 股映射、来源依据、质量问题、校验、保存和创建后初始化进度。

自由对话保留为补充输入，不再承担识别固定选项的唯一职责。改变结构化选项后，当前草稿标记为过期，必须重新生成或手动修改后重新校验。

### 3.2 异动雷达页

文件：`v2/frontend/src/components/MarketDiscoveryPanel.tsx`

在 `CandidateReview` 内增加页面级状态：

```text
candidate_review
    -> domain_configuration
    -> validation
    -> saved
```

点击“通过候选”后：

- 不改变 URL；
- 不调用页面导航；
- 不清除异动排名、快照详情和候选来源；
- 在当前候选下方展开同一套领域创建工作台；
- 自动填入领域建议 ID、候选名称、触发日期和来源只读证据；
- 让用户选择与主动创建相同的研究偏好；
- 在偏好区提供明确的“确认偏好并生成草稿”主按钮。反向候选已经确定研究对象、板块和触发日期，点击后直接调用统一生成接口，不要求用户在对话中再次描述领域或板块；对话框仅保留为可选的补充修订入口；
- 将候选来源事实锁定为只读；
- 保存后仍留在异动雷达，并显示正式领域 ID、保存结果和初始化待办。

反向生成采用服务端分步协议：第一步生成领域 YAML，第二步单独生成产业链 JSON。产业链提取器只接受同时包含非空 `chain_id` 和标准 `layers` 的对象；模型返回的 `<tool_call>`、Python 校验脚本、计数字典或其他通用 JSON 只作为非标准输出提示，不得回填到产业链编辑器。第二步调用使用 JSON 输出约束并明确禁止工具调用，避免模型把“校验结构”误当成“输出产业链”。

产业链 JSON 回填前复用正式领域配置闸门中的产业链规则，至少检查节点层级、A 股映射、供给数据覆盖率和 `mapping_scope` 参考证据。发现可由模型修订的产业链问题时，服务端最多追加一次独立的 `chain_quality_repair` 请求，要求完整返回同一 `chain_id` 的标准 JSON；修订仍失败时保留可编辑结果并展示剩余阻断项，不能把结构可解析误报为正式可保存。

建议从 `DomainConfigPanel.tsx` 中抽出共享组件：

```text
DomainCreationWorkbench.tsx
├── CreationIdentitySection
├── ResearchPreferenceControls
├── LlmGenerationSection
├── DraftPreviewSection
├── ValidationGateSection
└── InitializationStatusSection
```

`DomainConfigPanel` 只负责主动创建的页面容器，`CandidateReview` 负责反向来源上下文和候选状态，两个容器都调用 `DomainCreationWorkbench`。

### 3.3 状态与按钮规则

| 当前状态 | 可用操作 | 禁止操作 |
|---|---|---|
| `candidate_review` | 查看证据、通过候选、拒绝候选 | 直接保存正式领域 |
| `domain_configuration` | 选择偏好、输入补充说明、生成草稿 | 在未生成草稿时保存 |
| `generated` | 编辑、重新生成、校验 | 用旧校验结果保存 |
| `blocked` | 查看问题、修改、重新生成 | 保存正式领域 |
| `validated` | 查看规范化结果、保存 | 修改后直接保存 |
| `saved` | 查看领域 ID、初始化状态、刷新 | 重复创建相同正式 ID |

按钮必须显示明确的处理中、失败、阻断和成功状态。LLM 返回“已保存”不改变页面保存状态，只有服务端 `/config/save` 成功后才显示正式保存。

## 4. 后端统一创建服务

### Task 1: 定义统一领域创建契约

**Files:**

- Create: `v2/backend/app/domains/creation.py`
- Modify: `v2/backend/app/api/domains.py`
- Modify: `v2/frontend/src/api/client.ts`
- Test: `v2/backend/tests/test_domain_creation_contract.py`

实施步骤：

1. 在 `creation.py` 定义 `CreationOrigin`、`ResearchPreferences`、`DomainCreationContext` 和请求归一化函数。
2. 对枚举、周期和列表进行服务端校验，非法值直接返回 422，不静默改写。
3. 反向来源只接受 `candidate_id`，服务端读取候选和来源快照形成 `source_facts`。
4. 直接来源不允许携带候选 ID。
5. 给直接和反向请求生成相同的 prompt context，区别只在 `origin` 和来源事实。
6. 添加测试：同一组偏好生成的两个上下文除来源元数据外结构一致；前端传入伪造分数不会改变服务端来源事实。

验收：

- 直接请求能构造 `direct_creation` 上下文；
- 已批准候选能构造 `reverse_discovery` 上下文；
- 未批准、已拒绝或不存在的候选无法进入领域创建；
- 非法偏好被明确拒绝；
- 不新增数据库表。

### Task 2: 统一 LLM 领域生成输入

**Files:**

- Modify: `v2/backend/app/domains/wizard.py`
- Modify: `core/llm/prompts/domain_wizard.py`
- Test: `v2/backend/tests/test_domain_wizard_structured_preferences.py`

实施步骤：

1. 将 `DomainWizardChatRequest` 增加 `preferences` 和 `origin` 字段。
2. 将统一创建上下文传给提示词构造器。
3. 将固定追问改为“已确认配置摘要”；只有缺失真正必要信息时才提出问题。
4. 明确 LLM 只负责产业逻辑、产业链层次、节点语义和候选映射建议。
5. 明确 LLM 不得创造股票代码、公司名称、新闻来源、资金数据或供给事实。
6. 要求模型一次输出完整 YAML 和完整标准 Chain JSON，不能输出半截 JSON、旧版顶层 `nodes` 或额外 `_chain` ID。
7. 解析后先执行结构检查，再回填编辑区；失败时返回具体错误，不丢失上一轮消息。

验收：

- 用户选择偏好后，模型不再重复询问相同问题；
- 模型仍能根据补充文本理解特殊研究重点；
- 缺 Chain JSON、错误 ID、旧结构和不成对映射均被拦截；
- 真实 LLM 不可用时页面显示可读错误，不写入领域。

### Task 3: 让预览和保存使用同一创建上下文

**Files:**

- Modify: `v2/backend/app/domains/configuration.py`
- Modify: `v2/backend/app/api/domains.py`
- Modify: `v2/backend/app/market_discovery/formal_preview.py`
- Test: `v2/backend/tests/test_domain_creation_preview_save.py`

实施步骤：

1. `preview` 接收结构化偏好和来源引用，并将其写入规范化预览，不写文件。
2. `save` 再次从候选 ID读取反向来源，不能信任前端传来的来源字段。
3. 保存前复跑 YAML、Chain JSON、ID、映射、供给覆盖、历史边界和来源校验。
4. 保存时把 `research_preferences` 和 `origin` 写入 YAML；Chain JSON 保持统一结构。
5. 保存成功后返回正式领域 ID、配置版本、产业链版本和初始化状态入口。
6. 去掉旧的候选正式化路径中重复构造 YAML/JSON 的逻辑，统一调用领域创建服务。
7. 正式新路径稳定后删除不再使用的旧跨页 formal preview/formalize 前端入口和重复后端分支，不添加兼容层。

验收：

- 主动创建和反向创建的正式 YAML 可用同一校验器读取；
- 反向领域包含来源追溯但不改变产业链标准；
- 修改草稿后旧预览不能保存；
- 相同领域 ID的覆盖规则保持现有显式确认要求；
- 保存失败不写半成品文件。

## 5. 前端共享组件施工顺序

### Task 4: 抽取共享领域创建工作台

**Files:**

- Create: `v2/frontend/src/components/DomainCreationWorkbench.tsx`
- Modify: `v2/frontend/src/components/DomainConfigPanel.tsx`
- Modify: `v2/frontend/src/components/MarketDiscoveryPanel.tsx`
- Modify: `v2/frontend/src/api/client.ts`
- Modify: `v2/frontend/src/styles.css`

实施步骤：

1. 将现有领域 YAML/JSON 编辑、LLM、预览、保存和初始化区移动到共享工作台。
2. 给工作台增加 `mode`、`origin`、`sourceFacts`、`onSaved` 属性。
3. 主动容器传入空来源事实；异动容器传入候选服务端返回的只读来源事实。
4. 将偏好控件放在 LLM 交互前，避免生成后用户才发现研究边界未配置。
5. 将“生成草稿”和“校验草稿”分离；生成不代表校验通过，校验不代表保存。
6. 将所有动态按钮改为稳定 key，禁止同一候选重复渲染产生重复 React key。
7. 统一 loading、empty、partial、blocked、error、saved 六种状态。

验收：

- 主动配置页可独立完成完整流程；
- 异动雷达在候选详情下展开同一工作台，不改变 URL；
- 两个入口的 YAML、Chain JSON 和校验展示版式一致；
- 页面切换和候选切换不会把上一个创建会话带入下一个对象；
- 现有领域监控、题材详情、研究工作台和数据源其他页不受影响。

### Task 5: 清理旧入口和路由跳转

**Files:**

- Modify: `v2/frontend/src/main.tsx`
- Modify: `v2/frontend/src/components/MarketDiscoveryPanel.tsx`
- Modify: `v2/frontend/src/styles.css`

实施步骤：

1. 删除异动候选审阅中的跨页 `openDomainWorkspace` 或同类配置跳转。
2. 删除领域题材页中指向异动雷达的领域配置跳转按钮。
3. 保留用户主动进入 `领域配置` 的一级导航入口。
4. 在异动雷达页内使用局部锚点或折叠区定位创建工作台，不修改浏览器路由。
5. 保存后不自动跳页，只在当前页面显示正式领域和初始化状态。

验收：

- 主动创建全程停留在领域配置页；
- 反向创建全程停留在异动雷达页；
- 浏览器刷新后不会伪造已保存状态；
- 其他业务页的领域、题材和研究跳转参数没有变化。

## 6. 初始化和领域完成态

### Task 6: 将保存后的初始化提示嵌入两个入口

**Files:**

- Modify: `v2/frontend/src/components/DomainCreationWorkbench.tsx`
- Reuse: `v2/frontend/src/api/client.ts`
- Reuse: `v2/backend/app/domains/initialization.py`
- Test: `v2/backend/tests/test_domain_creation_initialization_linkage.py`

保存成功后在当前页面显示：

1. 配置保存成功；
2. 领域 ID、配置版本和产业链版本；
3. 初始化七项状态：题材热度、行情、财务、个股 Alpha、产业链机会、结构化催化、其他当前必需步骤；
4. 当前阻断原因和可执行任务；
5. 初始化任务进度和刷新按钮；
6. 完整图谱仍作为后置专项，不伪装成已完成。

初始化读取必须以保存后的正式 `domain_id` 为准，不能继续使用候选 ID或页面中的建议名称。

## 7. 测试施工顺序

### 7.1 后端单元和接口测试

按以下顺序执行：

1. `pytest v2/backend/tests/test_domain_creation_contract.py -q`
2. `pytest v2/backend/tests/test_domain_wizard_structured_preferences.py -q`
3. `pytest v2/backend/tests/test_domain_creation_preview_save.py -q`
4. `pytest v2/backend/tests/test_domain_creation_initialization_linkage.py -q`
5. 现有领域配置、候选治理、正式预览和异动雷达专项测试。
6. `python -m compileall v2/backend/app core`
7. `pytest v2/backend/tests -q`

关键断言：

- direct/reverse 两条路径最终通过同一个正式校验器；
- 反向来源由服务端根据候选 ID读取；
- 结构化偏好完整进入 prompt 和 YAML；
- LLM 不可用、返回空内容或返回非法 Chain JSON时不写入；
- 候选未通过治理时不能生成正式领域；
- 同 ID重复保存遵循显式覆盖规则；
- 不新增事实表，不复制行情、资金和新闻源数据。

### 7.2 前端构建测试

```text
cd v2/frontend
npm run build
```

期望：TypeScript 检查和 Vite 构建成功，只允许已有的 chunk 体积提示，不允许类型错误或运行时导入错误。

### 7.3 人工验收路径

主动路径：

1. 打开 `领域题材 -> 领域配置`。
2. 填写一个新的领域 ID和名称。
3. 选择短/中/长期、事件/趋势、A 股或海外范围、研究重点和产业链范围。
4. 输入一段补充描述，点击生成配置草稿。
5. 检查 LLM 不再重复询问已经选择的固定问题。
6. 检查 YAML 的 `research_preferences` 与页面选择一致。
7. 检查 Chain JSON 的 `chain_id` 与领域 ID一致，且使用标准 `layers`。
8. 点击校验，确认所有结构问题可定位到具体字段。
9. 修改一个偏好，确认保存按钮重新变为不可用并要求重新生成/校验。
10. 校验通过后保存，确认当前页面显示正式领域 ID和初始化进度。

反向路径：

1. 打开 `数据源 -> 异动雷达`，扫描一个有可用来源的交易日。
2. 展开一个异动排名，确认板块、资金、原因和来源证据可见。
3. 生成候选并完成候选治理，通过候选。
4. 确认页面仍停留在异动雷达，排名和候选证据没有消失。
5. 在候选下方选择研究偏好；点击“确认偏好并生成草稿”，确认无需重复描述领域、板块或触发日期即可生成草稿；对话框只用于可选补充。
6. 生成领域草稿，确认异动日期、候选 ID和来源快照以只读方式展示。
7. 修改前端可见的来源分数或候选名称，确认服务端不会接受伪造来源事实。
8. 校验并保存，确认正式 YAML与主动路径使用同一结构，仅 `origin` 不同。
9. 确认当前异动雷达显示保存成功和初始化待办，不发生页面跳转。

阻断验收：

- 删除 Chain JSON 后保存必须阻断；
- 把 `chain_id` 改成其他 ID 后保存必须阻断；
- 将 A 股代码和公司名称数量改成不等长后保存必须阻断；
- 使用旧版 `nodes` 结构必须阻断；
- 候选未通过治理时不能进入正式领域保存；
- LLM只回复自然语言时不能误判为已生成配置。

## 8. 交付顺序与完成标准

### 第一阶段：契约和后端闭环

完成 Task 1、Task 2、Task 3。目标是两个入口即使暂时共用旧 UI，也能通过同一服务产生、校验和保存同一套领域配置。

完成条件：后端专项测试通过，主动和反向 API 都能返回同结构草稿，非法 Chain JSON全部阻断。

### 第二阶段：主动创建页

完成 Task 4 的主动路径部分。目标是用户在 `领域题材 -> 领域配置` 中通过结构化控件完成一次配置，不依赖固定多轮追问。

完成条件：主动路径人工验收通过，偏好能够在 YAML 和 LLM 请求中追溯。

### 第三阶段：异动雷达页内创建

完成 Task 4 的反向路径部分和 Task 5。目标是点击通过候选后，在异动雷达当前页面展开完整领域配置，不跳转。

完成条件：反向路径人工验收通过，来源证据只读，保存后的正式领域可被统一领域加载器读取。

### 第四阶段：初始化联动和清理

完成 Task 6，删除已替换的旧跨页入口和重复正式化逻辑，完成全量回归。

完成条件：两个页面都显示保存后的初始化进度；旧入口不存在；后端全量测试、前端生产构建和两条人工路径均通过。

## 9. 主要风险和处理原则

| 风险 | 处理 |
|---|---|
| 候选来源事实被前端篡改 | 只提交候选 ID，服务端重新读取来源快照 |
| LLM仍输出旧版 Chain JSON | 统一 prompt 加结构自检，解析后执行标准校验 |
| 两条路径出现不同 YAML | 预览和保存只调用统一创建服务 |
| 结构化选项过多导致页面拥挤 | 使用分组控件和折叠高级选项，核心选择保持首屏可见 |
| 保存后页面跳转造成上下文丢失 | 保存结果在当前入口内展示，禁止自动路由跳转 |
| 新旧组件重复维护 | 抽取一个 `DomainCreationWorkbench`，容器只负责来源和页面状态 |
| 旧 formalize 分支继续产生另一套格式 | 新路径稳定后删除重复分支，不增加 fallback 或迁移层 |

## 10. 最终完成定义

本专项完成后，用户应能得到下面的体验：

```text
主动创建：领域题材 -> 领域配置 -> 选择研究偏好 -> 生成 -> 校验 -> 保存

反向发现：数据源 -> 异动雷达 -> 通过候选 -> 当前页展开配置 -> 选择研究偏好 -> 生成 -> 校验 -> 保存
```

两条路径的最终 YAML、Chain JSON、质量闸门、映射规则、版本登记和初始化进度完全一致；只有反向路径额外保留异动来源追溯。用户不需要在两个模块之间来回跳转，也不会因为 LLM 的自由文本回复而绕过结构化配置和质量校验。

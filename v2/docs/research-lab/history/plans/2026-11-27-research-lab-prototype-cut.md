# 第五包｜同一角色任务内的合成样例原型试跑切片

2026-11-27 施工接口与验收设计。实际状态见[施工历史 §55.35](../2026-11-21-research-lab-construction-sop.md)：纯内核、正常服务真实合成 worker、两版修订/同事复查、来源用途拒绝及输出复用已有工程证据；模型决定均固定，未取得真实角色自主选择证据。正式研究计算仍须用户批准并明确启动。下列盘点为开工时依据，当前实现差异以本节及施工历史为准。

依据：[当前交接](../../../research-lab-current-handoff.md)、[施工 SOP §7、§9](2026-11-27-research-lab-collaboration-sop.md)、[差距审核](../2026-11-27-research-lab-collaboration-audit.md)、[主方案](../../2026-11-05-agent-research-lab-plan.md)、[研究决策手册 §1–4](../../2026-11-25-research-decision-handbook-v1.md)。案例范围仍为原 A–F；下一工程正常入口可复用 E 的已审目录题，不新增研究题，不重跑水位计。

## 1. 本片要补什么，以及可以提前做什么

目标是同一 `version/task_id/request.binding` 内完成：角色提出要验证的能力、自己给合成输入和预期 → 保存原型版本 → 实际执行受控组合操作 → 取得实际输出与差异 → 自己修订或给出有据暂留理由 → 同事读取指定版本复查 → 负责人审阅其对正式提案的影响。平台只提供统一交接、来源、执行权限及可发现的操作能力，不替角色选择数据、方法、预期、图表或下一尝试。

第五包能够独立前置的理由：任务身份、工作区、原票工具循环、协助消息及按任务恢复已经存在；纯合成执行内核不需要改负责人首单、`ask_role` 返修或正式计算入口。SOP §9 已允许前置盘点第五包。可先做纯内核及隔离负例、来源分类设计，随后接正常工具循环。第四包有未完项不等于样例内核必须停工，但不能把内核单测写成角色正常入口已通过。

最小正向链使用角色正常发起的合法协助请求即可；不要求先开放所有动作返修。若这条链自然遇到动作拒收，沿第四包已实现范围保存并接回；未覆盖的动作仍明确待接，不能由开发者改角色答案绕过。施工中 `research_team_tools`、运输、dispatch、workspace 等共享文件仍须明确单写者，不能以提前施工为由并写。

## 2. 实际代码盘点：能复用的与当前缺口

| 位置 | 实际已有能力 | 本片不能误认的能力 |
|---|---|---|
| [research_team_tools.py](../../../../backend/app/api/research_team_tools.py) `ALLOWED/instructions/_perform` | data 的受控目录/窗口取证；method 的发现、检查及 `preview_recipe`；请求只接受特定 JSON 参数，结果经安全投影 | 当前只列 data/method；`discover` 主要发现已选日内目录。不是所有角色、所有任务的合成原型能力发现 |
| 同文件 `accept` | 工具请求先写 `role_local_tools` 原日志，按具体任务请求绑定和 turn 保存 request/result；同 turn 同 intent 复用；冲突和未决拒绝；已核结果有 notebook 来源 | 入口先要求 `intraday_catalogue`。合成试跑若沿此条件原样接入，将错误要求角色先选择正式目录 |
| 同文件 `completion_packet/messages/consumed_history/consumed_sources/validate_source` | 后继实际 wire 按本任务已见安全来源重建；`tool:<result journal binding>` 可追溯原 request/result 和 notebook 来源 | 当前工具来源只支持 `tool:`，并将结果值并入角色材料。没有“合成样例”证据分类；不能把样例结果直接装成普通数据读取回执 |
| [research_team_round.py](../../../../backend/app/api/research_team_round.py) `begin.tool_loop` | 同一角色任务内多次取证和模型续答，生产票与实际材料范围可核 | 当前 loop 受日内目录前置限制。允许合成原型的任务不能因此被挡在循环外；也不能顺手放开未获准的数据读取 |
| [research_intraday_recipe.py](../../../../backend/app/api/research_intraday_recipe.py) `PriceRecipe/review_capabilities/preview` | 对已登记 minute receipt 组合 `paired_returns/ordered_paired_returns/peer_aggregate`，校输入窗口/范围，形成 review-only preview/hash | **不加载价格行值，不执行算子，不生成 actual/expected/diff。** 当前 `max_length=3` 是这份价格预检合同，不是所有研究方法的菜单上限 |
| [research_intraday_plan.py](../../../../backend/app/api/research_intraday_plan.py) `preview` | 将当前可核真实取证回执绑定为同窗计划输入，检查时窗和主体 | 这是计划准入预检，不是合成样例执行；不能把 prototype ref 填进 `result_refs` 冒充 minute receipt |
| [research_internal_recipe.py](../../../../backend/app/api/research_internal_recipe.py) `advance` | 方法提案/复核 claim、原票恢复、方案采纳或缺口处置 | 目前调用上述 preview，不是角色自行准备并运行样例 |
| [execution.py](../../../../backend/app/research_lab/execution.py)、[worker.py](../../../../backend/app/research_lab/worker.py) | 已维护固定代码 worker、指纹、输入完整性、Windows Job Object、限时/内存/输出、原子发布；worker 不接受生成代码 | `validate_spec` 只接受现有正式方法固定参数；`execute` 会复制正式 snapshot。不能为绕过批准直接调用它试样例，也不能塞新 method 字符串假装支持 |
| [baseline.py](../../../../backend/app/research_lab/baseline.py)、[description.py](../../../../backend/app/research_lab/description.py) | NumPy/pandas 的纯计算与输出函数已有实现 | 它们绑定特定研究方法和字段，不能把角色新设计改写成已有方法来求通过 |
| [intraday_reads.py](../../../../backend/app/research_lab/intraday_reads.py) | 已审正式来源受控只读扫描、不可用/未决、结果指纹及受控摘要 | 本地读取的次数/字节限制与模型调用是不同资源层；不把其现有 `8` 次限制继承给样例或 LLM，也不在本片顺手修改该层 |
| [team_consultation.py](../../../../backend/app/research_lab/team_consultation.py) | 同事直接协助、真实 paid origin、回信/消息及来源链 | 当前 `has_material_basis` 对普通非意图 ref 的判别不足以区分样例与正式观测。引入 prototype ref 前必须补齐相应使用范围校验 |

`execution.py` 当前通过 `env=dict(os.environ,...)` 启动固定 worker。Job Object 约束资源和子进程数量，不是文件/网络访问沙箱。固定代码“没有这些能力入口”和 OS 已强制拒绝这些访问须分开描述；不能把现状写成任意代码已安全隔离。

## 3. 依赖核对与选择

项目仅本次找到根目录 [requirements.txt](../../../../../requirements.txt)；未找到 v2/backend 专用依赖清单。根清单和当前运行解释器版本不同，不能拿 requirements 的数字冒充实际已测运行时。

| 依赖 | 根 requirements | 本次已安装版本 | 本片用途/决定 |
|---|---|---|---|
| pydantic | `>=2.6.0` | 2.13.4 | 复用 `planning.Contract(extra=forbid,strict=True)` 及 discriminated union；输入、操作参数、预期和回执都用显式类型 |
| pandas | `==2.2.0` | 2.2.3 | 已有成熟表操作；按注册 handler 调用公共 API，不开放 Python 表达式 |
| numpy | `>=1.26.0` | 2.3.5 | 有限数值检查、显式容差比较；先用现有能力 |
| scipy | `>=1.12.0` | 1.17.1 | 已安装；首片不需要因此引入研究统计方法 |
| pyarrow | `==15.0.0` | 24.0.0 | 既有正式文件链使用；首片合成输入只用内联有类型 JSON，不必生成或接收 parquet 路径 |
| psutil | `>=7.2.0,<8` | 7.2.0 | 工作进程资源观测，复用已验证模式 |
| pywin32 | `>=306`（Windows） | 311 | Job Object、进程生命周期；不宣称其自动阻断文件和网络 |
| jsonschema | 未直接声明 | 4.25.1 | 无需把偶然的间接安装变成生产依赖；首片用 Pydantic 现有合同 |
| duckdb | `==1.0.0` | 未安装 | 不选择一个当前不可用的 SQL 执行器；也不开放 SQL 字符串 |
| polars | 未声明 | 未安装 | 不为本片新增第二套 dataframe |
| pytest | 未在根清单声明 | 9.0.3 | 工程验收工具；不是角色执行能力 |

决定：复用 Pydantic + pandas/NumPy + SQLite 哈希日志 + 已有 Windows 受控进程模式。首片无新增第三方包。每次运行指纹只记录实际使用包的版本、注册算子版本和执行器代码指纹；不向角色发送解释器路径、环境变量、用户目录或整份环境清单。

## 4. 最小接口：原任务、一个工具回合、一个可追溯结果

建议新增 `research_lab/prototype.py`（合同、注册操作及纯执行/比较）、`research_lab/prototype_worker.py`（固定 worker），在已有 `research_team_tools` 分派两个明确的工具动作：

```text
{tool_request:{op:"prototype_capabilities"}}
{tool_request:{op:"prototype_run", prototype: PrototypeSpec}}
```

这不是新的研究任务、队列或 SQLite 服务。仍由已有工具日志以 `[role_local_tools, version, role, request_binding]` 保存 request/result，沿原 turn 续答。`prototype_capabilities` 无需日内目录，输出当前可执行操作的 typed schema、版本、输入输出形态、资源限制和缺能力时的提交方式；原 `discover` 的目录含义不冒充此能力发现。角色可自行组合、提出目录外设计，不能执行的说明“可设计、暂不可执行”。

角色权限来自当前本题授权及实际已派任务，由服务端核准，不接受模型自填 `authorized=true`。原请求和材料范围不因一次样例而重写。任何已登记职责在其已派任务内可以使用获准的合成试跑能力；不能把 data/method 当前数据工具白名单误当所有职责的永久研究边界。实际收件和往返仍须按角色完整 packet 生成 schema。

`PrototypeSpec` 最小字段：

```text
purpose: 要验证的具体能力
decision_use: 不同结果怎样影响下一步
parent_prototype: null | 本人已见的指定原型版本引用
revision_reason: 本次输入/操作/预期的变化及原因
tables: {名字: {columns:[{name,dtype,meaning}], rows:[有类型的内联合成值]}}
steps: [{id,operation,operator_version,inputs:[表或前序step引用],parameters}]
output: 指定的step引用
expectation: {columns,rows,keys,order,comparison:{mode,rtol,atol}}
failure_recognition: 怎样识别不符合原型目标（角色说明）
```

每步只能引用已定义表或前序输出，名称唯一；校验顺序即可，不先建设通用调度 DAG。参数不接受函数、模块名、脚本、SQL、表达式字符串、数据文件路径、URL、snapshot/result_ref 导入或读取本机的指令。数字必须有限；表值仅为有类型的有限数值、布尔、null 或受长度/字符约束的合成类别标签。叙述字段与可执行参数严格分开。已有 `planning.canonical(allow_nan=False)/seal` 可复用。

样例及预期由原角色生成并实际付费回件证明其原点。角色自拟的预期是“角色预测”，不是开发者隐藏验收答案。隐藏测试 oracle 只供工程校验，不送入模型。`synthetic=true` 自述不能授权读取或外发任何未审本机材料。

## 5. 可组合执行的最小能力，而非新的方法模板

首片可交付两类通用表操作作为工程接口：显式列间算术，以及显式分组/归约。各自用维护中的 pandas/NumPy API，实现为固定 handler 和 Pydantic 参数合同。算术的列/运算、归约的分组键/目标列/统计量、缺失值处理和输出名称均由角色选择；缺失行为不得由平台静默替它决定。支持什么必须由实际 registry 描述和版本决定，不声称所有运算已具备。

工程选择这两类是为了验同任务内多步组合、反例和修订，不是规定 E 案必须采用这些方法。首条正常测试的样例、方法参数和预期仍来自固定模型回件中的角色决定，记录证据等级为固定供应方。真实角色自主选择需要后续官方模型回件另验；开发者不在运行中替角色改输入或期望。

维护方式是向已有工具代码注册新的 typed handler、版本及其独立合同测试。若角色提出 join、排序、滚动窗口或目录外算法，本片不能执行就保存原设计、所缺原语及拟验证的行为，由负责人判断是否提交通用能力需求；平台工程随后评估实现。不能直接执行角色生成的函数，也不能把设计改写成平台现有操作后称原问题已回答。不要把首片操作枚举升级成产品永久菜单。

实际比较可复用 `pandas.testing.assert_frame_equal`/NumPy 数值比较的成熟语义，但需把对齐键、排序规则、dtype、NaN/null 语义及容差冻结在合同内。输出结构化差异，不复制异常原文。`matched` 只表示“实际输出符合这次角色自拟预期”，不表示预期正确、方法有效或正式提案已获批准。

## 6. 固定 worker 与原子回执

纯 worker 只收到序列化的 `PrototypeSpec`、固定操作版本及资源合同；不接 `Workspace`、正式数据路径、数据库连接、批准 ID 或模型凭据。它只调用已注册的固定 handler。禁用 `eval/exec`、`DataFrame.eval/query`、动态 import、用户插件和子进程命令入口。Python 字符串只是值，不能变成可执行内容。

复用现有执行器的“固定代码 + 输入/代码指纹 + Job Object + 原子终态发布”模式，不调用会复制正式 snapshot 的 `execution.execute`，不为此大改已通过的正式执行器。新 worker 用白名单最小环境、固定代码位置、专属工作目录和已拥有的进程句柄；不继承整份 `os.environ`。只从结构化 stdin/专属输入文件读取样例，只写自己的结果。固定操作模块不导入正式数据 facade、模型客户端或网络工具。

这里的首片边界是受信任固定代码的能力约束，加资源和生命周期约束；不是任意 Python 安全沙箱。若将来开放任意生成代码，需要另行设计 OS 访问隔离和权限，本片不借 Job Object 宣称已完成。

当前结构合同为 canonical 输入 128 KiB、最多四表、每表 256 行/16 列、16 步、实际输出/差异 64 KiB，另有包含保留设计的完整 receipt 上限。纯内核边界已实际试跑。固定 worker 配置 15 秒、512 MiB Windows Job ProcessMemoryLimit、单子进程；时间/输出超限有实际终态证据，低内存工程情形最终由超时结束，不能称内存超限终止已独立验到。样例输入按 canonical JSON 原子落盘，stdin 只送 GO；不同于最初未验证的 10 秒提议。限制只保护单次样例资源，不限制 LLM 次数、总轮数或费用。超限不替角色缩样、换方法或改变研究判断。

临时运行目录置于项目根 `_tmp/prototypes/<opaque run_id>`，路径从不外发。正常结果小且有界，输入、预期、实际输出、差异及指纹均落已有持久日志；角色引用的是 journal ref，不依赖临时文件永远存在。完整写入结果/来源后才清自己的临时目录。未决运行保留现场供核对；不能先清理再用不存在的 artifact 充回执。

建议结果合同：

```text
PrototypeResult {
  kind:"synthetic_prototype", prototype_version, parent_prototype,
  input_hash, program_hash, expectation_hash, kernel_fingerprint,
  operator_versions, executor_version, dependency_versions,
  status:"matched"|"mismatched"|"unsupported_operation"|"invalid_spec"|
         "resource_exceeded"|"failed"|"unknown",
  actual_output, differences, safe_diagnostics,
  usage:{elapsed_ms,peak_memory,output_bytes},
  sample_scope:"synthetic_only", formal_execution_authorized:false
}
```

`matched/mismatched` 都是有效结果，交原角色自行判断；`unsupported_operation` 保留原设计，不能偷换成科学上不可行。结构错误只给固定字段路径/规则/允许选项，不回显任意脚本或异常原文。实际结果未返回的用量记未知，不填零。

## 7. 身份、重复、恢复与修订

运行前先写原任务工具 claim，绑定 `version/task_id/request.binding/turn`、实际工具动作原票、样例/操作/预期 hash 及执行器版本。原 paid raw 本地保留；对外只有经审核的合成投影、必要角色意见、当前工具结果和 schema。

同 turn/同 payload 返回原结果，同 turn/不同 payload 拒冲突。另 turn 换措辞但样例、操作、参数、预期和能力版本未变，不再执行同一次尝试；返回已有版本并说明无新可执行差异，不设次数硬上限。有区分力的新输入或不同实现可建后继版本，必须显式引用父版本及改变的决定。改预期但不改输入/程序时可复用实际输出，仅重作比较并标记 `expectation_only`，不能据此自动宣称算法得到独立验证。

建议把“计算输出身份”和“预期比较身份”分开：`kernel_fingerprint=seal(input,steps,operators,executor,versions)`；`prototype_version=seal(kernel_fingerprint,expectation,parent_version)`。这不是另建两套队列，只是避免修改预期重复运行同一纯内核。

若 worker 已产生结果但 journal 未收件，先按原 attempt/fingerprint 重读、核实际产物并接回；进程或结果状态未知时不盲起新 worker。明确失败有安全结果后，原角色可自行改下一版本。模型续答若已发送未知，沿现有原工具票恢复，不因本地运行已成功而换账户重发 LLM。独立任务继续工作。

正式统计单独核对：`prototype_runs`、耗时/资源、模型票和正式 `chain_compute_links/flow_v2_starts` 不能混账。原型不写正式 compute reservation、approval 或 start。现有正式授权守卫维持原样。

## 8. 新来源类别：阻止样例结果变成正式观测

当前来源采用独立 `prototype:<result journal binding>`，复用已有 notebook `tool_source` 事件并加入必需的可信 `evidence_kind=synthetic_prototype`；没有再增一套 source 日志。类别由原实际工具 request.op 和结果推导，`validate_source` 精确复验事件，不信模型自述。其余工具也明确 availability_evidence、design_preview 或 capability_diagnostic。保留原 `{ref:{value,version}}` 材料范围形状；来源类别在原型入口放行前已接入全部叶用途核查。

| 内容 | 来源类别与可以证明的事实 | 不能证明/不能进入的槽位 |
|---|---|---|
| 角色自拟输入 | `synthetic_input`：本次角色造了这些值及其含义 | 不是正式市场/用户原始序列、覆盖或总体分布 |
| 自拟预期 | `role_expectation`：角色预期给定输入会产生什么 | 不是验收 oracle，也不是独立实证 |
| 实际输出与差异 | `synthetic_prototype`：固定版本操作在该合成输入上的程序行为 | 不能填正式读回执 `result_ref`、正式 snapshot、覆盖数、研究收益或正式结果 artifact |
| 同事复查 | `prototype_review`：谁检查了哪一原型版本、指出什么问题 | 同一份样例不因两个人复查变成两份独立正式数据证据 |
| 既有目录摘要/受控读回执 | 保留原有声明、可核程序事实、可得性或正式输入分类 | 不因与样例并列而自动提高为正式结果 |

实际复用 `research_team_tools.validate_source(db,version,ref)` 核 exact journal request/result、原 task/turn 及 notebook 唯一来源；`require_current_result` 另核实际产物、输入/代码/输出指纹。`consumed_history/messages/completion_packet` 使用真实 `source_ref`，不硬拼 `tool:`。扩展实际工具材料时保留源类别，原 packet 不回写。

原角色进度、方法设计、原型说明及合法 peer 回信可引用 prototype ref，描述“这次样例的行为”。建议以结构化 `prototype_findings`/原型记录承载该类结论，避免现有自由文字 `observed` 让适用域不清。对正式观测/计划输入的字段做来源类型校验；不能靠搜索自然语言来猜科学真假。

`peer:` 转述要递归保留 synthetic 根源，`supported` 只表示该答复有出处。正式数据准入按具体字段要求检查所有根来源，不是“混入一条 dataset ref 就算全部实证”。必须覆盖：本角色续答、progress 后继、helper 实际可见材料、依赖任务继承、summary、正式方法/输入准入和正式计划编译。任何 prototype-only 或混有 synthetic 根源的 ref 都不能作为正式观测输入；负责人想用正式数据检验时，另走原始数据准入和用户具体计划批准/启动。

DeepSeek 发送守卫重建实际 consumed history 和 prototype source，验证当前来源及完整 scope；peer 守卫证明实际发起 ask 的 paid wire，而不是拿最初原角色 raw 替代。禁止通过伪造 source_kind、修改 expected、拼接别人的 run ref 或多跳 peer 消息升级权限。

## 9. 最小正常入口与施工划分

第一条正常红例建议新建 `test_team_prototype_api.py`，沿现有 `create_app/lifespan → POST team-review/jobs → 负责人真实派工 → 原角色工具动作 → 实际固定 worker`。只固定最终模型供应方；不手造工作区、结果、producer 或人工把产物转抄给角色。

采用原 E 案现有已审目录背景，负责人派一个原型设计任务和一个独立留存任务。原型角色按自己的回件选择合成表、组合步骤和预期；不要求分配 `intraday_catalogue`，不得读取正式数据。先发现能力，再保存并实际运行第一版，取得 mismatch/结构化差异后由同一角色修改有区分力的输入或操作并再次执行，再直接询问适合的同事复查指定版本。对方通过正式运输守卫获取安全 prototype 来源、返回有出处意见；原角色接回并提交“该样例下的行为、适用限制、正式方案还缺什么”，负责人汇总。整个过程无用户派工、无正式 compute start。

正常红例已确认无日内目录时 tool loop 未接入；修正后能力发现通过，继而 prototype_run 未接执行的业务红转绿。两版修订/同事复查的正常服务九票已通过，模型选择固定、worker 实际执行。开发者直接运行纯函数仍单列内核证据，不能替代这些 normal 路径；真实官方角色自主选择待验。

可分为以下有边界的小切片；每片先红后绿，只验新增接点：

1. **纯内核/合同，可独立前置。** 固定操作注册、角色内联样例、实际输出与结构差异、代码版本和资源边界；输入/参数/未知操作负例。无正式 façade、无模型发送。只证明内核。
2. **工具与来源。** 新工具动作不依赖日内目录；claim/result 复用现有日志；prototype 来源注册/验证；实际 continuation wire/schema；正式输入拒绝 synthetic。此片涉及共享文件，明确单写者后落盘。
3. **同任务修订/复查。** 原任务多次样例、父版本及期望变更记录；合法 AskRole 传递指定版本，真实 peer origin、回信接回、依赖继承与负责人证据。成功分支不重跑。
4. **恢复/前端。** 原本地 attempt 与模型原票的两种收件间隙分别验；前端显示版本、输入意义、实际/预期差异和限制，支持继续对话。代码指纹、资源详情可折叠，勿把实现细节塞进研究主流程。

工程任务可按：A 纯内核/worker与依赖指纹；B 工具日志/源验证与 wire；C normal API、隔离/洗白负例及前端读模型断言；主代理控制共享合同、文件归属和历史记录。这里只给可用分工，不在本设计任务启动生产修改或额外代理。

## 10. 必须保留的反例与验收判据

- 缺算子：保留原样例/原设计和具体不支持项，不能执行模型代码，也不能偷偷套正式方法。
- 正式来源输入：file/path/URL/snapshot/result_ref 读取和任意 import/exec 均拒绝；日志保留安全错误，正式数据读取器/执行器调用数为零。
- 动态来源洗白：本角色 final、progress、helper、依赖及多跳 peer 都不能把 prototype ref 送进正式观测、正式数据输入或用户授权状态；意图来源也不能经样例变成实证。单独增加 `refs=[dataset,prototype:…] → peer:A → peer:B → 正式观测/计划输入` 的负例，不能凭 `any(dataset 根)` 放行；现有 `has_material_basis(any)` 正是需要替换为按用途核全部根源的落点。
- 版本/重复：同 turn 重复只一份结果；同任务只换叙述不重复跑；真实不同样例可以继续；旧版本和 mismatch 不覆盖；改预期单独标识。
- 恢复：worker 结果落盘/入 journal 前、模型付费回件/本地收件前各有断点；同票未知不重发，不偷起另一次 worker；独立留存任务照常完成。
- 同事复查：核确切 prototype 版本和来源闭包，不转整本旧回件；真实正式 helper 运输守卫通过，不用开发者转抄代替。
- 账本：试跑及修订次数真实可读；正式 `chain_compute_links` 与 `flow_v2_starts` 新增数均为零，未自动批准/启动/结项；LLM 费用未返回记未知。
- 证据等级：固定供应方选择、固定 worker 实际执行、真实官方角色自主选择分别记录。只有下一 normal 测试实际跑通的部分才标固定验过；本文件所有新接口仍是设计。

第四包 progress/ask/coordination 动作返修已有工程证据，无进展负责人后继仍待接。第五包正在核常驻恢复、前端和共享回归；未知本地 attempt 不盲起新进程。未取得真实官方角色自主样例选择及正式同题计算交付证据，不能据工程切片声明整体完成。

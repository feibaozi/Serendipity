# 受控自主方法施工记录

施工依据：[SOP](controlled-method-sop.md)。2026-12-06开始；目标进行中，未通过项不得按完成计算。

## 包0：只读基线

- 原D `pending-request.json` 为 `request:null`，持久请求文件71个；未续发、未重算、未修改旧D。原前端exec session64120仍运行，PID32004／启动器42468；只读系统进程清单仅见这两个Python进程，无研究消费者。会话日志包含过去请求，不视为本次新执行。
- 本项目无 `.git`；上级Git命令配置报无法切换目录，不能创建真实worktree／提交。沿用户指定工作目录实施，变更与验证逐项记本文件，不初始化Git，不触碰上级仓库。
- Python实际依赖：Deep Agents0.7.43、pandas2.2.3、NumPy2.3.5、PyArrow24.0.0、SciPy1.17.1；Docker SDK和matplotlib未安装。HarnessProfile实际支持tool_description_overrides；BaseSandbox公开协议提供execute、upload_files、download_files、id四个实现点，其余文件工具可继承，不必重写。
- 主机Windows11家庭版10.0.26200，逻辑CPU24、物理内存约31.4GiB、检查时可用约14GiB；C空闲约24.5GiB，D约138.4GiB。普通沙箱CIM／服务／WSL访问被拒，随后仅提权只读核清，不把权限拒绝当组件不存在。
- 现有WSL默认版本2，服务运行，但当前列表没有已注册发行版；HypervisorPresent=true，处理器虚拟化字段false的组合不足以断言虚拟化不支持，须以实际WSL2引擎启动验证。Docker CLI不在PATH，标准程序目录无二进制，卸载注册信息无匹配；遗留desktop-linux context指向dockerDesktopLinuxEngine，两条常用引擎命名管道均不存在；没有Docker进程。残留安装日志和context不是可用运行时。
- **结论：没有查到可复用的Docker引擎。** 实际容器与Python隔离验收尚未开始；需真实用户批准[具体部署方案](controlled-method-deployment.md)，不自行安装系统组件、不使用宿主执行作为替代。

### 接口预检与施工顺序裁定

1. 包1合成后端与包2正式执行共用同一容器能力，但正式容器不暴露给Agent文件／execute工具；避免自由编程扩大真实数据外发。
2. 包2新方法最小链未验通前不删除旧单Agent DSL；此顺序只保护当前可用版本，不新增双路运行fallback。新路径收口后直接删除过时工具。
3. 包3的工具说明精简与过期计划正文过滤不依赖Docker，可在等待部署授权时先做离线TDD；暂不改程序契约、不改提示词、不启动研究。之后与新文件／execute工具集成复验新增部分。
4. 本阶段工程临时文件统一 `_tmp/single-agent-controlled-method/`，不用skill默认临时目录；现有进度记录充当施工ledger，不另造重复记录体系。Git缺失不阻断授权的文件开发。

## 用户部署决定

用户答复：**“暂不安装，先完成可独立开发部分”。** 因此没有下载安装器、安装Docker／WSL、启用服务、接受许可或重启系统，也没有安装项目Docker SDK。部署方案保留，状态改为暂缓，不把沉默或工程进展当作安装许可。

## 包3先行：工具说明和当前视图

### 变更

- `method_harness.py`增加仅单Agent使用的HarnessProfile，通过SDK公开tool_description_overrides精简工具说明；SDK的TodoListMiddleware需用其公开tool_description参数单独覆盖，否则该说明仍长3873字符。已定向复现并修正；没有改SDK源码。
- `single_agent.py`仅在既有两处运行入口选用该profile，核心PROMPT、模型、批准语义、工具参数／权限和研究工具集合不变。封存团队沿原profile，未接入新定义。
- `single_agent_context.py`对当前有效计划只引用当前程序，不再复制同一源码；过期计划只呈现outdated状态，不再把旧正文、旧样例与当前方法混呈。真实结果仍不进入模型。
- 新测试 `test_single_agent_tool_projection.py`实际经SDK执行虚拟工作区写文件→读文件→答复，捕获发送包；验证全部工具参数、权限不变，thinking原文及工具配对保留。该测试是固定供应方，不是模型自主验收。

### TDD与测量

先验失败：长工具说明、程序重复2次、过期计划仍带正文均复现；修后定向通过。工具说明首次修改尚未覆盖Todo中间件，测试保持失败后定位SDK接口再修，不靠弱化权限或提示词补救。

离线比较旧D已有实际请求与本版正常SDK产生的固定请求：工具18个→18个，JSON字符20191→11292，减少44.07%。参数schema逐项相同，变化仅描述。测量文件 `_tmp/single-agent-controlled-method/input-comparison.json`；这是字符体积，不是供应方token，也不承诺调用数同比下降。没有重新发送旧D。

**包3仍未整体收口：** 当前仍使用旧DSL能力契约；新Python文件／execute入口和按需能力索引须随包1–2接通后收口，届时删除过时方法说明，不为旧DSL再造一轮能力索引兼容层。

## 包1独立部分：薄适配和容器构建材料

- 新增 `method_sandbox.py`，直接实现已装Deep Agents BaseSandbox公开四项协议，文件辅助能力继承成熟SDK；Docker客户端由调用方显式传入，不自动发现远程引擎、拉镜像或执行宿主Shell。创建实例固定镜像ID、无宿主挂载、禁网、非root、cap_drop、no-new-privileges、只读根目录和受限tmpfs，并配置CPU／内存／进程预算。
- 输出流按字节预算收集；超时／超输出终止整个实例；运输失败也阻止下一条命令，避免状态不明后重复执行。终止失败如实记未知，不宣称已杀掉或自动重启。上传限私有workspace/tmp；下载仅接收有预算的单个普通文件，拒绝目录／符号链接，不解包到宿主目录。
- `v2/backend/research-runtime/`有Dockerfile、现有科学库版本清单和验收说明；实际基础镜像摘要、Linux依赖解析、Docker SDK版本锁和镜像ID均待部署后核定，未构建镜像。
- 增加9项离线API契约单测及3项显式启用的真实容器探针。未设置测试镜像时后者明确skip；一旦指定镜像，SDK／daemon／镜像不可用应失败，不把异常静默算跳过。

**尚未实现／验证：** 适配器未接研究Agent运行入口，execute继续被现有研究profile禁用；没有容器实际隔离证据，没有真正Python试跑，没有新计划或正式计算。合成容器终止后tmpfs文件丢失，必须先由方法生命周期保存当前项目、再分发一次性试跑实例；这不是已完成的恢复能力，包2需接入，不能直接拿当前薄适配声称可自主修所有资源失败。正式数据私有实例、分块输入、多产物交付和旧DSL删除也尚未实施。

## 验证汇总

| 验证 | 实际结果 | 证据 |
|---|---|---|
| 工具／当前视图、thinking、去重、模型选择、原JSON退修 | 13通过 | `projection-green.xml` |
| 首次普通沙箱扩大回归 | 出现失败标记，随后正常FastAPI测试挂起；已终止该测试会话，没有研究任务 | 原现场暂保留 `pytest-regression/`；未取得首个失败完整堆栈，原因未定，不笼统记全通过 |
| 相同扩大回归在本机权限运行 | 25通过、3真实容器探针跳过 | `regression-retry.xml`；只使用隔离工程合成夹具 |
| 加运输故障保护后的扩大回归 | 27通过、3跳过 | `final.xml`；含正常SDK、FastAPI、批准合成执行和重复启动 |
| 再补终止失败未知态的定向验收 | 9项沙箱单测通过 | `sandbox-final.xml`；先红后绿见 `kill-red.xml` |

测试报告均在根目录 `_tmp/single-agent-controlled-method/`。一次Starlette／AnyIO弃用警告未改，属于依赖兼容提示，不影响本次通过；不为此扩展重构。上述正式执行测试用的是工程造的临时数据与测试授权，不是用户研究计算，更不是新D获批。

## 后续独立衔接补验：SDK后端注入

再次核对包1时确认 `method_harness._graph` 仍把后端写死为StateBackend；薄适配尚不能进入正常SDK。按TDD先复现 `run() got an unexpected keyword argument 'backend'`，再将SDK原有backend参数直接透传，不新增执行器路由、fallback或提示词。省略参数仍由成熟SDK使用其默认StateBackend；现有研究profile继续禁用execute，没有切换生产研究路径。

新增固定供应方＋假Docker API的原生SDK验证：执行失败退出码1→错误及原thinking配对回传→下一条执行返回0→最终答复。此处没有真实运行Python、没有真实模型修方法，不能标为自主修订或实际容器已验。修后沙箱／SDK／输入／thinking等定向27项通过，真实容器3项跳过，见 `sdk-backend-final.xml`。正常应用SDK／HTTP新增衔接复验2项通过，见 `backend-application.xml`；仅工程合成计算，不是新D正式执行。

同时修正连接边界：探针原先在SDK建立连接后才核local URL，可能先连到环境变量指定的远程引擎。新增 `connect_local_engine()` 在调用官方SDK前拒绝远程DOCKER_HOST，仅接受默认本地端点、Unix socket或本机Windows命名管道；构造函数仍显式接收调用方客户端，不自动启动引擎。4项固定SDK连接测试先红后绿，不安装依赖、也不真的连接daemon。当前沙箱离线测试共14项；生产工具和权限未增。

剩余部分需要实际容器先证明读写、Python、资源及隔离，再按SOP进入方法生命周期。继续堆固定回件不能替代这个前置，故不提前删除DSL或切换正式执行。

## 当前状态与唯一下一步

包0调查完成；包1仅薄适配／构建材料和离线契约通过，实际容器未验；包2未开工；包3已完成可独立的工具说明和当前视图部分，整体未收口；包4未启动。**总目标未完成。**

新增DeepSeek真实调用0次、研究计算0次；原D仍71份请求、pending=null。未重启前端，运行中的前端仍是原加载版本，本次不能把源码测试通过冒称已在线切换。工程测试均结束，无新增常驻执行器。

可独立部分已做到该前置边界；按SOP“先完成容器最小真实端到端再删除旧方法路径”，不越过环境前置继续搭建并切换未经实际执行的正式链。**唯一下一步：用户决定允许部署后，按现有方案安装／核定运行时，再验包1真实合成最小链；当前不重复请求安装，也不触发研究。** 部署暂缓不是研究已完成或用户要求暂停整个目标，目标保持未完成。

### 阻塞审计

2026-12-06第三个连续目标轮次复核：两条本机Docker引擎命名管道仍不存在（错误2），项目Docker SDK仍未安装。第一轮已提交方案并收到“暂不安装”；第二轮继续完成可独立的SDK后端注入及连接保护；本轮没有可越过包1真实运行前置的必要施工项。前两轮属于实际进展，本轮不是运行任务的等待，也不重复成功测试来制造进展。相同部署阻点持续三轮，当前必须等待真实用户改变部署决定或提供可用的受控运行环境，目标应标为blocked而非complete／paused。原目标范围不缩减，已验结果保留，后续从包1真实最小链接续。

## 用户批准部署后的接续（当前）

用户现已明确允许安装并启用Docker Desktop／WSL2，程序及镜像优先D盘、不自动重启，要求恢复原目标。因此前述部署暂缓及blocked原因已撤销，不是当前权限限制。

- 官方安装器4.101.0.247714共603889584字节，从desktop.docker.com获取；网络低速及TLS中断时保存已有范围，按同一ETag及HTTP Content-Range补齐后合并。最终Docker Inc. Authenticode签名Valid，SHA256 `A0B3689ECAB384BD17DB0D34C1AE4C9FF84E3923A309473D42E1D4C7B930A492`，不是从镜像站取包。
- 使用官方per-user安装模式、WSL2后端、关闭Windows容器集成；未传accept-license或自动重启参数。原安装器PID45564已结束，真实安装日志明确Installation succeeded，HKCU注册版本4.101.0，InstallLocation为 `D:\Applications\Docker`。
- 安装设置记录 `wslDefaultDataRoot=D:\SerendipityRuntime\Docker`；实际存在 `disk/docker_data.vhdx` 与 `main/ext4.vhdx`，不是仅有目录配置。用户配置及CLI插件仍按Docker默认保存在C盘用户目录；程序和主要虚拟盘在D盘，不承诺C盘零写入。
- WSL2.7.3已安装，未重装。管理员检查VirtualMachinePlatform为Enabled→Enabled，changed=false、restartNeeded=false、rebootIssued=false，无需启用或重启。不要把12月4日旧日志的“Virtual Machine Platform not enabled”当本次故障。
- Docker桌面CLI状态running，本机Python SDK实际连接成功：Linux／x86_64、Engine29.10.1、overlayfs、24CPU、约15.3GiB引擎内存。真实容器和科学方法尚未运行，不能据引擎running标记包1通过。
- PyPI官方SDK7.2.0的wheel按元数据SHA256 `a3f45fdeb9165e2d25d9a1d02ddf3bc70fb572cf5ebbf9b58558c22caf29b71f`核验，已安装到项目venv，requirements-research.txt锁定版本；未升级系统Python或其他依赖。真实SDK HostConfig已校验接受现有资源参数。
- 原CLI进程未继承安装器新增PATH，首次pull在凭据助手定位阶段失败，未拉取。后续只在该进程PATH前置官方resources/bin，不关闭凭据存储或改全局代理。当前原pull进程session96907获取官方Python3.12基础镜像；查同一进程，不重复拉取或因观察超时重启。
- Docker首次可见页面是可选登录页，未出现需本轮接受的协议；没有登录或代接受法律条款。CUA点击Skip被输入保护／窗口几何不可用阻止，未成功操作；Linux引擎已running，不以可选登录阻断本地容器施工。

当前唯一下一步：沿原基础镜像pull核实终态、锁定摘要，构建科学镜像并验包1真实隔离最小链，再继续包2／3。旧D不续发、不重算；用户正式研究批准边界不变。

## 包1真实验收收口

官方基础镜像已拉取并固定 `python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64`，科学镜像由本机default Docker builder构建，无远程builder或私有研究文件上下文。先前desktop-linux context配default builder的命令被CLI拒绝、未构建，改用已验本机default context后成功；不是切换到其他执行方案。

### 实际暴露的问题及最小修正

1. Docker `put_archive` 在read_only rootfs＋HostConfig.Tmpfs组合上拒绝写入，原始API错误是 `container rootfs is marked read-only`；容器内普通写入正常。保存 `real-upload-failure.json`。采用官方local驱动的有容量限制tmpfs管理卷后，原生上传／下载API及Python都实际通过，见 `memory-volume-probe.json`；不取消只读根、不挂宿主目录、不改成宿主Shell或自制stdin协议。
2. 两个卷均由平台新建、标记为本次合成用途，不能让Agent指定驱动／设备／挂载来源；ExitStack按容器→卷清理，并处理构造失败。对应离线先红后绿15项，见 `memory-volume-red.xml`／`memory-volume-green.xml`。
3. 实际超时测试曾把成功终止误报未知：exec流先关闭，计时线程的kill确认稍后返回。固定延迟确认夹具已离线复现，修为cancel后等待本次计时回调完成再判状态，不增加历史对账或补状态。定向16项通过，见 `kill-ack-red.xml`／`kill-ack-green.xml`；真正终止失败仍保持未知、不重发。
4. 管理卷通过宿主Docker API写入的页可能计入daemon而非容器cgroup，**不再承诺所有工作区内存都包含在process memory quota里**。保守预算按进程2GiB＋两个卷768MiB／128MiB，合计最多约2.875GiB加运行开销核算；引擎实际约15.3GiB，宿主约31.4GiB。卷有独立size上限，CPU／进程／时长／输出限制仍有效，不是无限磁盘卷。

### 真实证据

- `base-container-smoke.json`：非root实际SDK写代码→Python运行→读回文件和结果，rootfs只读，源数据0。
- `real-base-integration.xml`：最初5项真实基础探针通过、超时确认1项失败，原结果保留，不抹成首次全绿。
- `real-scientific-integration.xml`：最终科学镜像7项全通过，含实际pandas／NumPy／PyArrow／SciPy、禁止外网与root写入、tmp容量、超时、输出终止、OOM cgroup计数、pids实际阻止spawn，以及正常Deep Agents写文件→实际AssertionError→固定修订→再次执行成功。
- SDK修订由固定供应方驱动，不是真实模型自主研究；资源压力是工程夹具，不计真实自主解阻。没有触碰QDC原始数据、没有正式研究计算、没有新DeepSeek请求。
- `v2/backend/research-runtime/image.json`保存当前环境：Python3.12.16，科学库与既有版本一致；当前image ID `sha256:c42982fdc46d8eee08c43de6431e68763f4ebabd3f1d6bcb25f5de12039c261b`。不再让Agent填写环境哈希，计划自动承接此当前配置。
- 清理检查：带本阶段标签的管理内存卷剩余0个，所有工程探针容器已关闭。Docker Desktop／WSL引擎作为已批准运行环境继续运行，不自动关停或重启。

**当前状态：包1收口；包2开始，包3剩余整合未收口，包4未启动。唯一下一步为Python文件项目→合成试跑→同程序计划的通用接口。** 只在新会话真实计划可审或新增真实用户关口时提问；不重算旧D。

包2实施边界：研究工作区只存当前合成项目；由平台承接当前代码、试跑、环境和确定信息，不让Agent复填schema／meaning／版本。真实输入仅进入获批的私有执行实例，不能作为研究Agent的文件后端。公开方法约定保持 `run(inputs, output_dir)`，方法与断言由Agent写，平台不造研究答案。使用当前沙箱ID维持同一会话工作区是普通文件生命周期，不新建历史绑定或重启恢复系统。


## 包2–3：Python当前项目、私有执行与工具精简工程收口

- `single_agent_project.py` 使用原生Deep Agents文件工具与Docker SDK：当前项目入口`method.py:run(inputs, output_dir)`，可含普通辅助模块；当前容器由平台持有，后续消息接回同一工作区，不新建重启恢复系统。试跑使用全新合成实例，保留原始Python错误；Agent可自行改代码或断言。相同成功试跑复用，代码改变后失效；Python缓存文件不作为研究源版本。平台自动承接当前源码，不要求角色填方法号、列meaning、预期schema或历史链。
- `single_agent_dataset.py` 删除原单Agent对4输入、16列、64标的／分片、366日和总100000行等固定门槛。按Agent选材读取Arrow/Parquet投影、65536行块，保留原始整数、日期、时间戳与普通业务名称，支持有效IANA时区。合成夹具验5输入、70分区、70标的、105000行／输入、27列和跨年范围；仅键覆盖核查确实不读指标。声明覆盖不用于错误剪除实际文件。保留512MiB当前派生副本物理预算、源权限与文件变化检查。当前完整副本复用，不重复读取值。
- `single_agent_execution.py` 直接承接当前Python文件、成功试跑、输入与固定镜像形成计划；无旧DSL兼容或fallback。正式研究依旧必须真实用户批准具体计划并授权启动。通过后只挂平台当前派生副本到私有容器`/inputs:ro`，不挂QDC源目录。私有backend标记model_accessible=false，harness入口直接拒绝。真实stdout/stderr/文件只在本地，模型仅见结构复核结果；工程夹具用特殊值确认没有出现在任何模型输入。执行未知／失败不自动重试；同计划成功启动返回原成果。
- `single_agent.py` 正常入口已使用受控合成backend；Deep Agents原生execute开放，task保持关闭。旧`single_agent_method.py`及仅针对旧DSL的测试删除；共享table_program与封存团队实现不改。核心PROMPT不改，无新审核人、提示原则或Agent填报。
- `single_agent_facts.py/web.py` 计划本地展示实际代码，任意普通结果文件可本地下载，Parquet前1000行预览；文本转义，HTML/JS不注入应用页面，下载强制附件。CurrentWork只承接当前文件索引／状态，方法源码不在计划上下文再铺一遍。保留reasoning_content原文及工具配对。工具定义实测11342字符，对旧20191减少43.8%；字符不是tokens，固定回件没有真实用量账单。

验收：`integrated.xml`47项全部通过，含8个真实隔离探针、2个真实Python项目场景、私有执行、正常Agent/HTTP入口、缓存与运输协议。`data-context.xml`13项通过；`projection-final.xml`3项通过。正常入口固定供应方10次/场景，真实容器执行了失败→原作者工具编辑→成功→计划→夹具授权执行→复核→前端→重复启动，不能称真实模型自主修订。新测试替代变更合同的旧测试，未宣称整个历史案例测试目录全部通过。

两账户官方余额状态：账户1可用、账户2明确不可用；未输出密钥。新真实模型请求尚未发，研究计算0；原D71条持久请求和原正式成果未改、未重算。唯一下一步：包4A新D九月窗口，真实Flash自主选材、Python编程与合成试跑；只在可审正式计划时请求批准启动。


## 包4A真实启动

新会话`d-python-controlled-flash-01`已按SOP原话启动，九月窗口；未提供表、字段、研究代码、标准答案或旧回件。原研究进程exec85546，不重启、不并发续发。首次returned1、pending=null，Agent自行调用ls及catalogue；其余结果仍运行中，尚无正式执行授权。模型配置保持Flash thinking，其他PROMPT不变。Goal后台仍保留旧安装等待时的blocked元数据，当前可用工具不提供active恢复操作；用户已明确撤销该阻塞，实际工程和此真实原进程已接续，不能把后台旧状态当作当前未获授权。


补充：`private-readonly.xml`实际尝试写工程夹具派生副本，Linux返回EROFS，1项通过；没有读取真实QDC指标。已按绝对路径核验后清理本轮官方安装器及范围下载片段19个，约803.0MiB；签名/hash/安装成功与验收报告保留，Docker程序及镜像未删。旧8707服务继续保留；新版本前端使用本机8708，避免旧进程持有旧模块而误判新实现。


## 包4A真实自主收口，包4B等待真实批准

原进程85546的研究工作已完成，全部52次请求returned，pending=null；最后一次答复与计划已保存，无未知请求。CLI随后因GBK不能打印Unicode减号报错退出，这是控制台输出问题，不是模型请求或研究失败，未重发或再运行Agent。

- Agent自行检索目录16次、覆盖核查3次，选定行情与稀疏复权因子；自行写426行Python入口、造样例与断言、读运行错误并修改，提交真实可执行计划。没有工程代选表、改研究代码、改样例、补答案或补状态；本轮模拟用户意图沟通0。合成开发使用原生execute18次，write_file3次、edit_file4次、read_file5次。
- trial_method6次：4次因相对路径收到笼统invalid_request；Agent自行排查并改用正确绝对路径后2次真实passed，最后成功记录与当前代码/计划一致、assertions_run=true。平台引发的路径绕行必须计入真实成本，不能归为算法困难。数组长度错误及收益/除权样例调整由Agent自主修订；成功路径未使用旧DSL。
- 52次用量：prompt1486371、completion31956、total1518327；其中prompt_cache_hit1104640、miss381731。官方账单未知，不把缓存tokens按未缓存价格当实费。对照旧D全程71次/1931434（含批准后5次/103476）只能作参考；新旧窗口、方法与输出复杂度不同，不作严格因果性能结论。当前新D正式执行0。
- 当前计划`db0f6ad77f72a7ab27840f69d0d00e72e2b817f1f374e628bd7dccff179c4109`：九月两股后复权日收益主口径，原始收益和源涨跌幅对照，平盘/近零单列、缺行不推断停牌，含缺口/阈值敏感性、例子及质量表。行情取2026-08-17至09-30，复权因子取2010-01-01至2026-09-30以承接稀疏历史事件；此为Agent选择，不是平台派定。所有真实数值仍待批准后本地执行。交易所日历/成因/科学结论没有因此被验证。

### 暴露的通用工程问题与最小修正

1. 路径接口没有与native execute的`/workspace`工作目录统一，笼统错误促使Agent复制目录、查找实现，实际4次拒绝。保存原现场，`relative-path-red.xml`独立真实容器复现后，使相对路径自然解析至/workspace，绝对/workspace或/tmp仍可用，拒绝父级穿越；相同文件的相对/绝对写法命中同一成功试跑，不增加提示词或字段。此修正是在真实Agent已完成后才部署，未中途改变研究代码；修后证据为离线+真实容器固定驱动，尚无真实模型新调用验证，不重跑成功研究来补票。
2. Windows CLI默认GBK在答复写盘后打印失败。`cli-utf8-red.xml`复现后，仅将CLI stdout设UTF-8；`cli-utf8-final.xml`3项通过（含已有当前索引/未知请求保护）。未重新调用模型。首次绿测的换行断言用了LF，在Windows实际CRLF，改为无关平台的splitlines断言，不修改研究答案。
3. `path-entry-green.xml`4项通过：相对路径/越界、原项目宽表/导入失败诊断、正常Agent/HTTP入口；不是再次真实模型自主研究。只重载新8708前端，旧8707不动；新服务PID41148/exec17236，无研究消费者运行，当前合成工作区保留以便原会话接续。

原计划、合成证据、当前源码及镜像只读核对一致；新页面`http://127.0.0.1:8708/research/d-python-controlled-flash-01`提供原答、完整源码和批准对象。摘要见`new-D-4A-summary.json`；实际HTTP核验见`new-D-plan-http.json`。旧D持久请求仍71，不续发不重算。

**唯一下一步：真实用户审阅当前九月具体计划并明确批准启动。未批准不得开始包4B。** 届时沿此原会话执行、复核、本地交付、边界追问和重复启动；暂不结项。包0–3与4A完成，完整真实正向闭环未完成；正式私有执行和交付目前仅工程夹具验过。


## 2026-12-07 包4B：真实用户批准后沿原会话完成流程验收

用户明确批准当前九月D计划并启动，暂不结项。原计划`db0f6ad77f72a7ab27840f69d0d00e72e2b817f1f374e628bd7dccff179c4109`未改变；正常8708 HTTP execute入口正式启动1次，成功生成10个本地文件。Agent沿原checkpoint自行调用review_execution一次、读取自身方法两次并交付，首轮HTTP44.4秒完成。复核是输入别名/获批代码/已存输出完整性，不是独立科学复算。

随后验收者按用户授权，经原messages入口提交中性追问：本次结果能否说明长期稳定联动或一家带动另一家、实际依据及还需的证据。未提供数值、标准答案或退修意见。Agent自行remember一次后答复，两次模型请求、HTTP32.6秒；明确单月同期计数不能证明长期稳定或带动，说明未剔除共同因子/无滞后或识别设计、日历未外部核验、实际结果数值未进入模型可读上下文。该中性追问是验收驱动，不冒称Agent主动提出追问。

重复启动核验从同一HTTP execute入口发同一获批对象，约0.069秒返回原结果；计划、当前方法、唯一执行记录、复核、当前答复及10份成果文件hash/size/mtime全部不变，模型请求57→57。没有第二次正式计算或补状态。最终实际页面/CSV下载HTTP200，下载与本地字节一致，真实主结果可见；state=delivered/reviewed=true/closed=false，pending=null，无研究消费者运行。本地前端8708与原8707继续提供查看，合成工作区留在原会话。

### 自主性和人工介入

- 研究Agent自行选材、写方法、造样例、试跑与修订、提交计划，真实用户批准后同一程序正式执行，Agent自行复核和交付；研究原题、用户批准与前端成果处于同一新D会话。
- 本批准后阶段工程代码修改0、研究代码/样例/答案改写0、人工研究状态补写0；验收者仅将真实批准转入正常入口、发送一个获准边界追问、做只读核验与重复启动。没有代用户批准、自动另起研究或结项。
- 前一阶段的通用相对路径/CLI编码修复仍记工程介入，不回写成全程完全无人；实际研究判断未由开发者代做。

### 用量（官方响应观测，实费未知）

| 阶段 | 返回请求 | 输入tokens | 输出tokens | 合计tokens |
|---|---:|---:|---:|---:|
| 批准前自主开发 | 52 | 1486371 | 31956 | 1518327 |
| 批准后复核交付 | 3 | 36260 | 2738 | 38998 |
| 证据边界追问 | 2 | 23226 | 2606 | 25832 |
| 本次批准后合计 | 5 | 59486 | 5344 | 64830 |
| 新D全程 | 57 | 1545857 | 37300 | 1583157 |

全程prompt_cache_hit1133696/miss412161；reasoning16608（已包含在输出统计中，不能重复加）。unknown0。对照旧D71次/1931434，新D少14次/348277tokens；旧D批准后5次/103476，本次批准后5次/64830。窗口、选材、算法与输出复杂度不同，只作工程参考，不作严格受控成本优劣实验，也不把token估价冒称官方实付账单。

### 严格质量仍未通过的项目

1. **辅助取数和验证被静默略过。** 平台当前派生副本的Parquet元数据显示：行情64行，所选adj_factor输入0行。这里只核已存副本元数据，不查新库、不重算；零行原因尚未进一步判定，不能说全库没有复权因子。Agent的程序在空/未匹配辅助数据时没有形成明确skipped结果，实际data_quality没有adj_factor_rows_checked/偏差等核查项；但首次交付与追问的“复权因子反算目前只证内部自洽”等措辞暗示已有验证证据。这一项严格证据边界未通过，保留原答，不替角色修。
2. **方法判断仍有过强陈述。** 如“raw与hfq差异只在除权日出现”“原始相关与残差相关差距就是共同因子贡献”，没有足够依据支持这样的排他性或分解解释。边界追问对长期/因果结论总体克制，不等于每个方法论表述均正确。
3. **读取/表述仍可简洁。** 正式交付两次read_file存在方法文本重叠，正文大量重述口径及输出说明；本轮未因此再修改提示词或输入结构，也未增加核验流程。Agent实际数值不可见时没有编出精确实际计数，而是指向本地结果，符合当前外发边界。
4. **验证范围。** 交易所日历、停牌/缺行成因、长期或因果关系未验证；结构复核不能替代科学正确性。数据库完善仍后置；辅助零行问题先如实记录。

结论：包0–3工程能力、4A真实自主和4B真实授权→执行→复核→前端→追问→幂等的流程已验；严格研究/解释质量部分未通过，不将“流程通”写成所有质量判据均通过。正式研究会话未结项，不自动再计算或返修。下一步由用户审阅剩余问题后决定是否聚焦辅助检查显式反馈/研究表述边界；本轮不恢复多Agent、不另立新题、不扩展数据库施工。

原始证据摘要：`new-D-4B-before.json`、`new-D-4B-start-response.json`、`new-D-first-delivery.json`、`new-D-boundary-response.json`、`new-D-repeat-start.json`、`new-D-4B-usage.json`、`new-D-4B-final-http.json`，均在本阶段_tmp目录；研究原件保留原会话，不回灌给模型。

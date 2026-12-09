# 本轮全新画像与判断标准

> 当前状态唯一见[专项总表](2026-10-17-global-object-graph-and-text-impact-upgrade.md#current-construction-status)（2026-11-04执行收口）。稳定证券准入、单一主定义及人工身份窗口已接入，两域57绑定/90简卡就绪，三篇正式小批及消费/缓存通过。证据、费用与边界见[执行验收](audits/2026-11-04-admission-domain-release/README.md)。不全量、不启调度、不推进Obsidian内部迭代；下方旧阶段状态仅作历史，不重判成功结果。

> 文档职责与旧口径替代关系统一见[现行口径矩阵](plan-index.md#最新版本功能与口径矩阵)。历史实验中的逐对象A/B评分、重复定义及当时待办不再作为当前施工要求；进度以全局专项当前总表为准。

日期：2026-10-12。36画像，47关系。

**历史快照标记（2026-10-17）**：本页保存10-12样本与旧四分类参考，不作为当前对象全集、生产画像或JEV输出要求。当前终点须追溯注册链节点/股票；JEV改用纳入/排除二分类，精读使用冻结v5，具体状态和接入顺序见[升级专项文首](2026-10-10-news-profile-recall-reading-upgrade.md)。不要为对齐新标准改写本页旧原答或把36画像/47关系当正式库规模。
从零编写，不读取旧画像。网络结构为实验研究组织，资料事实与范围设定分别标识。
公司采用4个海外真实实体，只验证身份共享/业务边；本轮不是A股映射验收。铠侠不填写未核验证券代码。
来源均为当前查阅资料，不是历史点时事实。预设语义结果只用于遍历，不是模型准确率。

## 2026-10-26审计收敛同步

对象/新闻画像、引用和传播判断标准保持原样；只删减无关运行审计，不以简化名义放宽画像或关系准入。 进入管理页或任务完成不再自动重扫；相反历史描述仅为旧阶段记录。[统一实施清单](2026-10-17-global-object-graph-and-text-impact-upgrade.md#审计收敛与执行边界2026-10-26)。

## 来源与事实
- micron_dc：[来源 Micron data center servers](https://www.micron.com/markets-industries/data-center-servers)，查阅2026-10-12
- micron_mobile：[来源 Micron mobile memory](https://www.micron.com/markets-industries/mobile)，查阅2026-10-12
- vertiv：[来源 Vertiv enterprise power and cooling](https://www.vertiv.com/en-us/campaigns/enterprise-power-cooling-and-services/)，查阅2026-10-12
- cdu：[来源 Vertiv CoolChip CDU 100](https://go.vertiv.com/CoolChip-CDU-100)，查阅2026-10-12
- nv_cooling：[来源 NVIDIA CS8500 system cooling](https://networking-docs.nvidia.com/cs8500sysum/system-cooling-design-overview)，查阅2026-10-12
- nv_dc：[来源 NVIDIA data center](https://www.nvidia.com/en-us/data-center/)，查阅2026-10-12
- nand：[来源 KIOXIA SSD endurance technical brief](https://americas.kioxia.com/content/dam/kioxia/en-us/business/memory/asset/KIOXIA-SSD-NAND-Endurance-Tech-Brief.pdf)，查阅2026-10-12
- f_memory / micron_dc：美光列出数据中心DDR4/DDR5、RDIMM、HBM及SSD产品，用于服务器和数据处理；不同产品不能视作同一用途。
- f_dram / micron_dc：资料将DDR5及内存模组列为服务器/数据中心产品，说明内存支持处理器的数据处理。
- f_hbm / micron_dc：资料将高带宽内存用于AI训练和加速相关计算平台，不意味着所有服务器均采用HBM。
- f_flash / micron_dc：资料同时列出数据中心SSD与3D NAND；其用途需区别于运行内存。
- f_mobile / micron_mobile：美光提供面向手机的内存和存储产品；移动用途不能仅凭存储名称等同服务器用途。
- f_nand / nand：铠侠技术资料解释SSD用NAND保存非易失数据，并区分不同应用的耐久需求。
- f_power / vertiv：维谛介绍数据中心UPS、供电分配和高密度应用的电力保障方案。
- f_thermal / vertiv：维谛提供数据中心风冷、液冷和混合热管理方案；方案选择依具体部署。
- f_cdu / cdu：CoolChip CDU产品资料描述机架内冷却液分配用于芯片直接液冷。
- f_loop / nv_cooling：CS8500手册描述部分模块液冷、部分部件风冷，并列出管路、歧管和CDU泵循环。
- f_compute / nv_dc：NVIDIA介绍数据中心计算和网络产品；具体平台组成与采购情况需个别资料。

## 判断标准

四种分流含义：
- continue：新闻与资料支持该步候选资格，不等于已确定影响
- conditional：业务路径合理，实际结果未知；条件携带后续，不得升级事实
- insufficient：业务范围/资料不足；暂停分支，不记录全局无关
- reject：当前路径产品/用途/必要条件明确不符；其他路径可独立通过
- entry筛选：原文是否讨论目标或提供具体业务线索？
- vertical筛选：当前变化是否可能涉及这个子级范围？名字未出现不能单独排除。
- horizontal筛选：新闻动作结合有来源业务边是否支持本步条件性传导？
- company筛选：显式公司或实际业务是否对应？不要求已获订单。
- 来源/身份/版本检查不是业务真实性判断
- 同条件较弱状态不重复扩展
- 不同机制保留
- 股票吸收终点
- 横向无固定次数上限
- 纵向切换权重不重置

新闻解析维度（尚未执行模型提取）：
- subject：区分报道主体、事件主体、产品用途与潜在受影响对象；不得相互替代
- action：采购/销售/部署/研发/取消/限制/风险分别保留，不能把采购额当供应商收入
- status：区分事实、计划、预测、否定、条件句；未来计划可进入候选，但不作已实现事实
- granularity：具体公司可直接终点；宽行业事件不自动召回全体公司
- time：发布日期、事件时间、资料查阅时间分开；本实验当前画像不支持历史真实性结论
- direction：召回覆盖正负事件，不在该阶段判断最终投资方向或分数

标注与最终精读规则：
- 参考判断在运行模型前冻结；依据原文事实、画像事实与逐边条件，禁止看模型答案改标签
- 合理用途传导但缺配置/订单时优先条件候选，不得默认排除；未知业务本身则资料不足
- 每次排除必须指出产品、用途或条件冲突，不能只说未提名称
- 别名仅帮助召回；泛称不充当具体公司身份，证券代码须结合市场与文本语境
- 不同路径支持同一公司时保留路径，不将重复路径当多份独立证据
- 模型需独立回答关系资格、引用、路径条件和未知项，不输出最终投资评分

权重0.9、横向衰减0.8、门槛0.01仅用于确定性机制测试，非业务优化结果。
公司层不以供应商订单已被证实为必要条件。资料不足不当无关，反向/循环不产生新事实。

## 全部画像

### 算力基础设施 / lab3:compute/root

- 身份/版本：node / fresh_20261012_v1；父级：无
- 研究范围（实验设定）：算力设备与部署，不覆盖所有科技公司
- 产品/检索分面：服务器、网络
- 用途分面：数据中心计算部署
- 别名：算力基础设施、服务器、网络
- 事实依据：f_compute、f_memory；来源：micron_dc、nv_dc
- 新闻线索（非硬条件）：采购、部署、扩建、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：泛AI话题不等于设备新增需求
- 未知项：设备配置与供应商；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：无
- 离开关系：lab3:compute/site / vertical

### 数据中心 / lab3:compute/site

- 身份/版本：node / fresh_20261012_v1；父级：lab3:compute/root
- 研究范围（实验设定）：部署事件，不自动代表全部设备采购
- 产品/检索分面：机房、计算基础设施
- 用途分面：云服务与数据处理
- 别名：数据中心、机房、计算基础设施
- 事实依据：f_compute、f_power；来源：nv_dc、vertiv
- 新闻线索（非硬条件）：建设、机房、投运、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：土地消息不等于服务器订单
- 未知项：IT采购阶段；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/root / vertical
- 离开关系：lab3:compute/server / vertical；lab3:compute/network / vertical；lab3:power/root / horizontal

### 服务器 / lab3:compute/server

- 身份/版本：node / fresh_20261012_v1；父级：lab3:compute/site
- 研究范围（实验设定）：整机采购部署，不等于特定元件订单
- 产品/检索分面：服务器系统
- 用途分面：数据中心工作负载
- 别名：服务器、服务器系统
- 事实依据：f_memory、f_compute；来源：micron_dc、nv_dc
- 新闻线索（非硬条件）：采购、销售、交付、取消、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：旧设备出售不同于新增采购
- 未知项：配置与采购数量；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/site / vertical
- 离开关系：lab3:compute/cpu / vertical；lab3:compute/gpu / vertical；lab3:compute/server_dram / vertical；lab3:memory/server_dram / horizontal；lab3:memory/dc_ssd / horizontal；lab3:thermal/server / horizontal

### 服务器CPU工作负载 / lab3:compute/cpu

- 身份/版本：node / fresh_20261012_v1；父级：lab3:compute/server
- 研究范围（实验设定）：研究处理器相关工作负载，不声称特定CPU供货
- 产品/检索分面：CPU、处理器
- 用途分面：通用服务器数据处理
- 别名：服务器CPU工作负载、CPU、处理器
- 事实依据：f_memory；来源：micron_dc
- 新闻线索（非硬条件）：处理器、通用计算、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：GPU新闻不自动对应CPU订单
- 未知项：供应商和架构；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/server / vertical
- 离开关系：无（终点）

### AI加速计算 / lab3:compute/gpu

- 身份/版本：node / fresh_20261012_v1；父级：lab3:compute/server
- 研究范围（实验设定）：计算平台应用，不等于HBM配置已确定
- 产品/检索分面：GPU、AI加速平台
- 用途分面：AI训练与推理
- 别名：AI加速计算、GPU、AI加速平台
- 事实依据：f_compute、f_hbm；来源：micron_dc、nv_dc
- 新闻线索（非硬条件）：训练、推理、加速、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：AI应用热度不证明硬件采购
- 未知项：平台型号与内存；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/server / vertical
- 离开关系：lab3:memory/hbm / horizontal；lab3:stock:NVDA / company

### 数据中心网络 / lab3:compute/network

- 身份/版本：node / fresh_20261012_v1；父级：lab3:compute/site
- 研究范围（实验设定）：网络设备范围，不泛化所有通信
- 产品/检索分面：交换系统、互联
- 用途分面：部署内的计算通信
- 别名：数据中心网络、交换系统、互联
- 事实依据：f_compute、f_loop；来源：nv_cooling、nv_dc
- 新闻线索（非硬条件）：交换机、互联、网络、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：手机通信不自动对应机房网络
- 未知项：设备型号；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/site / vertical
- 离开关系：lab3:compute/switch / vertical

### 交换系统散热配置 / lab3:compute/switch

- 身份/版本：node / fresh_20261012_v1；父级：lab3:compute/network
- 研究范围（实验设定）：以CS8500配置资料为例，不泛化全部交换机
- 产品/检索分面：交换模块、散热配置
- 用途分面：数据中心交换系统
- 别名：交换系统散热配置、交换模块、散热配置
- 事实依据：f_loop；来源：nv_cooling
- 新闻线索（非硬条件）：交换、模块、冷却、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：不能假定所有交换机液冷
- 未知项：新闻系统是否同配置；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/network / vertical
- 离开关系：lab3:thermal/hybrid / horizontal

### 服务器DRAM / lab3:compute/server_dram

- 身份/版本：node / fresh_20261012_v1；父级：lab3:compute/server
- 研究范围（实验设定）：算力链的内存用途节点，与存储链同名但独立
- 产品/检索分面：DDR5、RDIMM
- 用途分面：服务器运行内存
- 别名：服务器DRAM、DDR5、RDIMM
- 事实依据：f_dram；来源：micron_dc
- 新闻线索（非硬条件）：内存、服务器采购、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：NAND不等于运行内存
- 未知项：内存配置与订单；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/server / vertical；lab3:memory/server_dram / horizontal
- 离开关系：lab3:memory/server_dram / horizontal；lab3:stock:MU / company

### 存储与内存 / lab3:memory/root

- 身份/版本：node / fresh_20261012_v1；父级：无
- 研究范围（实验设定）：存储研究全局范围，子分支用途不统一
- 产品/检索分面：DRAM、NAND、SSD
- 用途分面：数据保存与运行内存
- 别名：存储与内存、DRAM、NAND、SSD
- 事实依据：f_memory、f_nand；来源：micron_dc、nand
- 新闻线索（非硬条件）：价格、产品、供需、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：泛芯片新闻不代表全部存储
- 未知项：细分产品；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：无
- 离开关系：lab3:memory/dram / vertical；lab3:memory/mobile / vertical；lab3:memory/nand / vertical

### DRAM / lab3:memory/dram

- 身份/版本：node / fresh_20261012_v1；父级：lab3:memory/root
- 研究范围（实验设定）：DRAM产品族，不等同所有SSD
- 产品/检索分面：DDR4、DDR5、HBM
- 用途分面：运行内存与高带宽应用
- 别名：DRAM、DDR4、DDR5、HBM
- 事实依据：f_dram、f_hbm；来源：micron_dc
- 新闻线索（非硬条件）：DRAM、内存、价格、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：不能从DRAM推广NAND价格
- 未知项：型号用途；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:memory/root / vertical
- 离开关系：lab3:memory/server_dram / vertical；lab3:memory/hbm / vertical

### 服务器DRAM / lab3:memory/server_dram

- 身份/版本：node / fresh_20261012_v1；父级：lab3:memory/dram
- 研究范围（实验设定）：存储链研究节点，身份独立于算力链同名节点
- 产品/检索分面：DDR5、RDIMM
- 用途分面：服务器运行内存
- 别名：服务器DRAM、DDR5、RDIMM
- 事实依据：f_dram；来源：micron_dc
- 新闻线索（非硬条件）：服务器、模组、采购、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：不能假定每家存储公司生产此产品
- 未知项：供应商与配置；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:memory/dram / vertical；lab3:compute/server / horizontal；lab3:compute/server_dram / horizontal
- 离开关系：lab3:compute/server_dram / horizontal；lab3:stock:MU / company

### 高带宽内存 / lab3:memory/hbm

- 身份/版本：node / fresh_20261012_v1；父级：lab3:memory/dram
- 研究范围（实验设定）：高带宽产品节点，不是普通服务器DDR
- 产品/检索分面：HBM
- 用途分面：AI加速相关内存
- 别名：高带宽内存、HBM
- 事实依据：f_hbm；来源：micron_dc
- 新闻线索（非硬条件）：HBM、训练、加速、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：AI新闻不自动证明HBM需求
- 未知项：是否采用HBM；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:memory/dram / vertical；lab3:compute/gpu / horizontal
- 离开关系：lab3:stock:MU / company

### 移动内存与存储 / lab3:memory/mobile

- 身份/版本：node / fresh_20261012_v1；父级：lab3:memory/root
- 研究范围（实验设定）：移动产品应用范围
- 产品/检索分面：移动内存、手机存储
- 用途分面：手机应用
- 别名：移动内存与存储、移动内存、手机存储
- 事实依据：f_mobile；来源：micron_mobile
- 新闻线索（非硬条件）：手机、移动、配置、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：与服务器业务不自动等价
- 未知项：型号份额；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:memory/root / vertical
- 离开关系：无（终点）

### NAND闪存 / lab3:memory/nand

- 身份/版本：node / fresh_20261012_v1；父级：lab3:memory/root
- 研究范围（实验设定）：NAND范围，不是DRAM
- 产品/检索分面：NAND、非易失闪存
- 用途分面：SSD的数据保存
- 别名：NAND闪存、NAND、非易失闪存
- 事实依据：f_nand、f_flash；来源：micron_dc、nand
- 新闻线索（非硬条件）：NAND、闪存、存储、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：扩建机房不证明NAND厂商扩产
- 未知项：用途与扩产；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:memory/root / vertical
- 离开关系：lab3:memory/ssd / vertical

### SSD产品 / lab3:memory/ssd

- 身份/版本：node / fresh_20261012_v1；父级：lab3:memory/nand
- 研究范围（实验设定）：SSD系统应用而非内存运行功能
- 产品/检索分面：固态硬盘
- 用途分面：非易失存储
- 别名：SSD产品、固态硬盘
- 事实依据：f_nand、f_flash；来源：micron_dc、nand
- 新闻线索（非硬条件）：固态硬盘、SSD、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：SSD不等于服务器DRAM
- 未知项：企业与消费规格；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:memory/nand / vertical
- 离开关系：lab3:memory/dc_ssd / vertical

### 数据中心SSD / lab3:memory/dc_ssd

- 身份/版本：node / fresh_20261012_v1；父级：lab3:memory/ssd
- 研究范围（实验设定）：只研究数据中心存储用途
- 产品/检索分面：NVMe SSD、数据中心SSD
- 用途分面：云与服务器存储
- 别名：数据中心SSD、NVMe SSD
- 事实依据：f_flash、f_nand；来源：micron_dc、nand
- 新闻线索（非硬条件）：云存储、SSD、采购、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：手机闪存配置不是机房SSD采购
- 未知项：采购量与耐久；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:memory/ssd / vertical；lab3:compute/server / horizontal
- 离开关系：lab3:stock:MU / company；lab3:company:KIOXIA / company

### 数据中心热管理 / lab3:thermal/root

- 身份/版本：node / fresh_20261012_v1；父级：无
- 研究范围（实验设定）：多方案并存，不假设统一液冷
- 产品/检索分面：风冷、液冷
- 用途分面：设备散热
- 别名：数据中心热管理、风冷、液冷
- 事实依据：f_thermal；来源：vertiv
- 新闻线索（非硬条件）：散热、部署、功率、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：机房增加不保证采用某种散热
- 未知项：方案与密度；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：无
- 离开关系：lab3:thermal/server / vertical；lab3:thermal/hybrid / vertical

### 服务器散热 / lab3:thermal/server

- 身份/版本：node / fresh_20261012_v1；父级：lab3:thermal/root
- 研究范围（实验设定）：服务器应用，非汽车热管理
- 产品/检索分面：服务器散热方案
- 用途分面：计算设备热管理
- 别名：服务器散热、服务器散热方案
- 事实依据：f_thermal；来源：vertiv
- 新闻线索（非硬条件）：服务器、散热、采购、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：汽车销量不能直接匹配
- 未知项：风冷或液冷；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:thermal/root / vertical；lab3:compute/server / horizontal
- 离开关系：lab3:thermal/liquid / vertical；lab3:thermal/air / vertical

### 芯片直接液冷 / lab3:thermal/liquid

- 身份/版本：node / fresh_20261012_v1；父级：lab3:thermal/server
- 研究范围（实验设定）：芯片直接液冷方案
- 产品/检索分面：直接液冷、冷却液分配
- 用途分面：计算芯片散热
- 别名：芯片直接液冷、直接液冷、冷却液分配
- 事实依据：f_cdu；来源：cdu
- 新闻线索（非硬条件）：液冷、芯片、方案、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：液冷不等于所有服务器标配
- 未知项：采用范围；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:thermal/server / vertical
- 离开关系：lab3:thermal/cdu / vertical；lab3:thermal/loop / vertical；lab3:thermal/cdu / horizontal

### 冷却液分配单元 / lab3:thermal/cdu

- 身份/版本：node / fresh_20261012_v1；父级：lab3:thermal/liquid
- 研究范围（实验设定）：CDU产品，不泛化所有冷却设备
- 产品/检索分面：CDU
- 用途分面：直接液冷循环
- 别名：冷却液分配单元、CDU
- 事实依据：f_cdu、f_loop；来源：cdu、nv_cooling
- 新闻线索（非硬条件）：CDU、分配、机架、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：风冷项目不自动增加CDU订单
- 未知项：容量与厂商；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:thermal/liquid / vertical；lab3:thermal/liquid / horizontal；lab3:thermal/loop / horizontal
- 离开关系：lab3:thermal/loop / horizontal；lab3:stock:VRT / company

### 液冷循环 / lab3:thermal/loop

- 身份/版本：node / fresh_20261012_v1；父级：lab3:thermal/liquid
- 研究范围（实验设定）：参考具体系统，不宣称通用配置
- 产品/检索分面：管路、歧管、泵循环
- 用途分面：冷却液输送
- 别名：液冷循环、管路、歧管、泵循环
- 事实依据：f_loop；来源：nv_cooling
- 新闻线索（非硬条件）：循环、管路、泵、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：其他液体输送不是服务器液冷
- 未知项：部署方案；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:thermal/liquid / vertical；lab3:thermal/cdu / horizontal
- 离开关系：lab3:thermal/pump / vertical；lab3:thermal/cdu / horizontal

### 液冷泵 / lab3:thermal/pump

- 身份/版本：node / fresh_20261012_v1；父级：lab3:thermal/loop
- 研究范围（实验设定）：液冷泵用途限定，不讨论全部水泵
- 产品/检索分面：CDU泵
- 用途分面：维持循环流动
- 别名：液冷泵、CDU泵
- 事实依据：f_loop；来源：nv_cooling
- 新闻线索（非硬条件）：泵、循环、冗余、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：民用水泵消息不自动相关
- 未知项：供货方；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:thermal/loop / vertical
- 离开关系：无（终点）

### 风冷方案 / lab3:thermal/air

- 身份/版本：node / fresh_20261012_v1；父级：lab3:thermal/server
- 研究范围（实验设定）：风冷与液冷可并存
- 产品/检索分面：空气冷却
- 用途分面：系统部件散热
- 别名：风冷方案、空气冷却
- 事实依据：f_thermal、f_loop；来源：nv_cooling、vertiv
- 新闻线索（非硬条件）：风冷、风扇、方案、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：风冷未被所有液冷项目替代
- 未知项：实际风冷范围；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:thermal/server / vertical
- 离开关系：无（终点）

### 混合散热配置 / lab3:thermal/hybrid

- 身份/版本：node / fresh_20261012_v1；父级：lab3:thermal/root
- 研究范围（实验设定）：具体系统混合方案，不替代新闻配置核验
- 产品/检索分面：风冷与液冷组合
- 用途分面：不同模块热管理
- 别名：混合散热配置、风冷与液冷组合
- 事实依据：f_loop、f_thermal；来源：nv_cooling、vertiv
- 新闻线索（非硬条件）：混合、配置、模块、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：不能按单种散热解释全部模块
- 未知项：系统与模块；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:thermal/root / vertical；lab3:compute/switch / horizontal
- 离开关系：无（终点）

### 数据中心供电 / lab3:power/root

- 身份/版本：node / fresh_20261012_v1；父级：无
- 研究范围（实验设定）：数据中心电力设备，不是全部能源行业
- 产品/检索分面：UPS、配电
- 用途分面：关键负载电力保障
- 别名：数据中心供电、UPS、配电
- 事实依据：f_power；来源：vertiv
- 新闻线索（非硬条件）：供电、扩建、可靠性、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：不能自动扩散所有发电企业
- 未知项：负载与方案；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/site / horizontal
- 离开关系：lab3:power/critical / vertical；lab3:power/distribution / vertical；lab3:power/deployment / vertical

### 关键供电保障 / lab3:power/critical

- 身份/版本：node / fresh_20261012_v1；父级：lab3:power/root
- 研究范围（实验设定）：保障方案，不等于所有项目需求
- 产品/检索分面：UPS系统
- 用途分面：连续运行与负载保护
- 别名：关键供电保障、UPS系统
- 事实依据：f_power；来源：vertiv
- 新闻线索（非硬条件）：保障、连续运行、负载、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：项目计划不等于已交付
- 未知项：设备采购；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:power/root / vertical
- 离开关系：lab3:power/ups / vertical；lab3:power/density / vertical；lab3:power/service / vertical

### UPS / lab3:power/ups

- 身份/版本：node / fresh_20261012_v1；父级：lab3:power/critical
- 研究范围（实验设定）：UPS产品范围
- 产品/检索分面：不间断电源
- 用途分面：关键负载保护
- 别名：UPS、不间断电源
- 事实依据：f_power；来源：vertiv
- 新闻线索（非硬条件）：UPS、电源、负载、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：UPS不等于电网发电量
- 未知项：型号容量；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:power/critical / vertical
- 离开关系：lab3:stock:VRT / company

### 高密度负载供电 / lab3:power/density

- 身份/版本：node / fresh_20261012_v1；父级：lab3:power/critical
- 研究范围（实验设定）：负载需求线索，不证明具体订单
- 产品/检索分面：高密度UPS方案
- 用途分面：高密度AI应用
- 别名：高密度负载供电、高密度UPS方案
- 事实依据：f_power；来源：vertiv
- 新闻线索（非硬条件）：密度、AI负载、增容、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：泛AI热度不足以证明增容
- 未知项：负载数据；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:power/critical / vertical
- 离开关系：无（终点）

### 供电分配 / lab3:power/distribution

- 身份/版本：node / fresh_20261012_v1；父级：lab3:power/root
- 研究范围（实验设定）：供电分配设备范围
- 产品/检索分面：配电设备
- 用途分面：基础设施电力分配
- 别名：供电分配、配电设备
- 事实依据：f_power；来源：vertiv
- 新闻线索（非硬条件）：配电、电力、建设、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：不从网络交换推断配电订单
- 未知项：方案规格；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:power/root / vertical
- 离开关系：lab3:power/rack / vertical

### 机架供电研究 / lab3:power/rack

- 身份/版本：node / fresh_20261012_v1；父级：lab3:power/distribution
- 研究范围（实验设定）：研究维谛目录中的供电分配用途，不作产品规格承诺
- 产品/检索分面：机架供电方案
- 用途分面：数据中心设备
- 别名：机架供电研究、机架供电方案
- 事实依据：f_power；来源：vertiv
- 新闻线索（非硬条件）：机架、供电、采购、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：机架名词不能证明配电采购
- 未知项：设备清单；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:power/distribution / vertical
- 离开关系：无（终点）

### 供电部署实施 / lab3:power/deployment

- 身份/版本：node / fresh_20261012_v1；父级：lab3:power/root
- 研究范围（实验设定）：项目阶段，区分计划与实施
- 产品/检索分面：部署方案
- 用途分面：数据中心投运
- 别名：供电部署实施、部署方案
- 事实依据：f_power；来源：vertiv
- 新闻线索（非硬条件）：投运、安装、计划、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：政策方向不等于安装完成
- 未知项：实施情况；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:power/root / vertical
- 离开关系：无（终点）

### 电力保障服务 / lab3:power/service

- 身份/版本：node / fresh_20261012_v1；父级：lab3:power/critical
- 研究范围（实验设定）：资料服务目录对应研究，不捏造合同
- 产品/检索分面：运维服务
- 用途分面：关键供电持续运行
- 别名：电力保障服务、运维服务
- 事实依据：f_power；来源：vertiv
- 新闻线索（非硬条件）：维护、服务、可靠性、取消、需求下降、供给受限、替代
- 排除边界（实验规则）：服务线索不等于硬件需求
- 未知项：服务合同；本条新闻是否已发生及实质影响需逐条核对
- 推断边界：用途仅支持候选，不证明供应商订单、价格或盈利
- 角色：独立产业研究对象；层级归属是实验设定
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:power/critical / vertical
- 离开关系：无（终点）

### Micron / lab3:stock:MU

- 身份/版本：company / fresh_20261012_v1；父级：无
- 研究范围（实验设定）：服务器和移动多业务，逐产品判断
- 产品/检索分面：DRAM、HBM、SSD、移动内存
- 用途分面：服务器和移动多业务，逐产品判断
- 别名：Micron、MU
- 事实依据：f_memory、f_dram、f_hbm、f_mobile；来源：micron_dc、micron_mobile
- 新闻线索（非硬条件）：明确提及公司、业务对应的采购/销售/技术/风险事件
- 排除边界（实验规则）：不得从行业归属自动推出全部业务或订单
- 未知项：非本新闻确定供应商；供应商份额、订单规模与利润影响
- 推断边界：同公司多节点映射仅公司精读一次；不反向扩散
- 角色：公司业务终点
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/server_dram / company；lab3:memory/server_dram / company；lab3:memory/hbm / company；lab3:memory/dc_ssd / company
- 离开关系：无（终点）

### Vertiv / lab3:stock:VRT

- 身份/版本：company / fresh_20261012_v1；父级：无
- 研究范围（实验设定）：电力与热管理多业务，单新闻公司结果去重
- 产品/检索分面：UPS、数据中心热管理、CDU
- 用途分面：电力与热管理多业务，单新闻公司结果去重
- 别名：Vertiv、VRT
- 事实依据：f_power、f_thermal、f_cdu；来源：cdu、vertiv
- 新闻线索（非硬条件）：明确提及公司、业务对应的采购/销售/技术/风险事件
- 排除边界（实验规则）：不得从行业归属自动推出全部业务或订单
- 未知项：项目采用不等于维谛获订单；供应商份额、订单规模与利润影响
- 推断边界：同公司多节点映射仅公司精读一次；不反向扩散
- 角色：公司业务终点
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:thermal/cdu / company；lab3:power/ups / company
- 离开关系：无（终点）

### KIOXIA / lab3:company:KIOXIA

- 身份/版本：company / fresh_20261012_v1；父级：无
- 研究范围（实验设定）：本轮仅核验SSD/NAND用途，不配置上市代码
- 产品/检索分面：NAND、SSD
- 用途分面：本轮仅核验SSD/NAND用途，不配置上市代码
- 别名：KIOXIA、KIOXIA
- 事实依据：f_nand；来源：nand
- 新闻线索（非硬条件）：明确提及公司、业务对应的采购/销售/技术/风险事件
- 排除边界（实验规则）：不得从行业归属自动推出全部业务或订单
- 未知项：不能推断DRAM业务；供应商份额、订单规模与利润影响
- 推断边界：同公司多节点映射仅公司精读一次；不反向扩散
- 角色：公司业务终点
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:memory/dc_ssd / company
- 离开关系：无（终点）

### NVIDIA / lab3:stock:NVDA

- 身份/版本：company / fresh_20261012_v1；父级：无
- 研究范围（实验设定）：按已查阅数据中心与系统手册范围
- 产品/检索分面：数据中心计算、网络
- 用途分面：按已查阅数据中心与系统手册范围
- 别名：NVIDIA、NVDA
- 事实依据：f_compute、f_loop；来源：nv_cooling、nv_dc
- 新闻线索（非硬条件）：明确提及公司、业务对应的采购/销售/技术/风险事件
- 排除边界（实验规则）：不得从行业归属自动推出全部业务或订单
- 未知项：平台新闻不证明全部元件收入；供应商份额、订单规模与利润影响
- 推断边界：同公司多节点映射仅公司精读一次；不反向扩散
- 角色：公司业务终点
- 来源支持边界：事实ID支持产品/用途背景；不保证画像所有研究分面均被来源逐项证实
- 待核实维度：细分营收和区域占比、客户与供货合同、替代品份额、真实事件的持续期及量级
- direct匹配：明确主体、产品或用途，名称/代码不是唯一判断条件
- indirect匹配：沿记录的业务边核验必要条件；缺实际配置可条件召回
- negative匹配：取消、限制和下降可相关；方向留给最终精读
- insufficient匹配：画像无法支持业务联系时暂停补资料，不冻结为全局无关
- 进入关系：lab3:compute/gpu / company
- 离开关系：无（终点）

## 逐边记录

| 边ID | 起点→终点 | 类型/机制 | 条件 | 依据类型/事实 |
| --- | --- | --- | --- | --- |
| v:compute/site | lab3:compute/root → lab3:compute/site | vertical/scope | child_scope_matches | research_classification / f_compute,f_power |
| v:compute/server | lab3:compute/site → lab3:compute/server | vertical/scope | child_scope_matches | research_classification / f_memory,f_compute |
| v:compute/cpu | lab3:compute/server → lab3:compute/cpu | vertical/scope | child_scope_matches | research_classification / f_memory |
| v:compute/gpu | lab3:compute/server → lab3:compute/gpu | vertical/scope | child_scope_matches | research_classification / f_compute,f_hbm |
| v:compute/network | lab3:compute/site → lab3:compute/network | vertical/scope | child_scope_matches | research_classification / f_compute,f_loop |
| v:compute/switch | lab3:compute/network → lab3:compute/switch | vertical/scope | child_scope_matches | research_classification / f_loop |
| v:compute/server_dram | lab3:compute/server → lab3:compute/server_dram | vertical/scope | child_scope_matches | research_classification / f_dram |
| v:memory/dram | lab3:memory/root → lab3:memory/dram | vertical/scope | child_scope_matches | research_classification / f_dram,f_hbm |
| v:memory/server_dram | lab3:memory/dram → lab3:memory/server_dram | vertical/scope | child_scope_matches | research_classification / f_dram |
| v:memory/hbm | lab3:memory/dram → lab3:memory/hbm | vertical/scope | child_scope_matches | research_classification / f_hbm |
| v:memory/mobile | lab3:memory/root → lab3:memory/mobile | vertical/scope | child_scope_matches | research_classification / f_mobile |
| v:memory/nand | lab3:memory/root → lab3:memory/nand | vertical/scope | child_scope_matches | research_classification / f_nand,f_flash |
| v:memory/ssd | lab3:memory/nand → lab3:memory/ssd | vertical/scope | child_scope_matches | research_classification / f_nand,f_flash |
| v:memory/dc_ssd | lab3:memory/ssd → lab3:memory/dc_ssd | vertical/scope | child_scope_matches | research_classification / f_flash,f_nand |
| v:thermal/server | lab3:thermal/root → lab3:thermal/server | vertical/scope | child_scope_matches | research_classification / f_thermal |
| v:thermal/liquid | lab3:thermal/server → lab3:thermal/liquid | vertical/scope | child_scope_matches | research_classification / f_cdu |
| v:thermal/cdu | lab3:thermal/liquid → lab3:thermal/cdu | vertical/scope | child_scope_matches | research_classification / f_cdu,f_loop |
| v:thermal/loop | lab3:thermal/liquid → lab3:thermal/loop | vertical/scope | child_scope_matches | research_classification / f_loop |
| v:thermal/pump | lab3:thermal/loop → lab3:thermal/pump | vertical/scope | child_scope_matches | research_classification / f_loop |
| v:thermal/air | lab3:thermal/server → lab3:thermal/air | vertical/scope | child_scope_matches | research_classification / f_thermal,f_loop |
| v:thermal/hybrid | lab3:thermal/root → lab3:thermal/hybrid | vertical/scope | child_scope_matches | research_classification / f_loop,f_thermal |
| v:power/critical | lab3:power/root → lab3:power/critical | vertical/scope | child_scope_matches | research_classification / f_power |
| v:power/ups | lab3:power/critical → lab3:power/ups | vertical/scope | child_scope_matches | research_classification / f_power |
| v:power/density | lab3:power/critical → lab3:power/density | vertical/scope | child_scope_matches | research_classification / f_power |
| v:power/distribution | lab3:power/root → lab3:power/distribution | vertical/scope | child_scope_matches | research_classification / f_power |
| v:power/rack | lab3:power/distribution → lab3:power/rack | vertical/scope | child_scope_matches | research_classification / f_power |
| v:power/deployment | lab3:power/root → lab3:power/deployment | vertical/scope | child_scope_matches | research_classification / f_power |
| v:power/service | lab3:power/critical → lab3:power/service | vertical/scope | child_scope_matches | research_classification / f_power |
| h:0 | lab3:compute/server → lab3:memory/server_dram | horizontal/usage | server_related | sourced_relation_or_scope_mapping / f_dram |
| h:1 | lab3:compute/server → lab3:memory/dc_ssd | horizontal/usage | storage_deployment_related | sourced_relation_or_scope_mapping / f_flash |
| h:2 | lab3:compute/gpu → lab3:memory/hbm | horizontal/usage | accelerator_related | sourced_relation_or_scope_mapping / f_hbm |
| h:3 | lab3:compute/server → lab3:thermal/server | horizontal/usage | thermal_scope_related | sourced_relation_or_scope_mapping / f_thermal |
| h:4 | lab3:compute/switch → lab3:thermal/hybrid | horizontal/usage | specific_configuration_related | sourced_relation_or_scope_mapping / f_loop |
| h:5 | lab3:compute/site → lab3:power/root | horizontal/usage | power_scope_related | sourced_relation_or_scope_mapping / f_power |
| h:6 | lab3:compute/server_dram → lab3:memory/server_dram | horizontal/scope_reference | same_business_scope | sourced_relation_or_scope_mapping / f_dram |
| h:7 | lab3:memory/server_dram → lab3:compute/server_dram | horizontal/scope_reference | same_business_scope | sourced_relation_or_scope_mapping / f_dram |
| h:8 | lab3:thermal/liquid → lab3:thermal/cdu | horizontal/usage | direct_liquid_adoption | sourced_relation_or_scope_mapping / f_cdu |
| h:9 | lab3:thermal/cdu → lab3:thermal/loop | horizontal/usage | liquid_loop_related | sourced_relation_or_scope_mapping / f_loop |
| h:10 | lab3:thermal/loop → lab3:thermal/cdu | horizontal/usage | liquid_loop_related | sourced_relation_or_scope_mapping / f_loop |
| c:0 | lab3:compute/server_dram → lab3:stock:MU | company/company_business | company_scope_matches | sourced_company_business / f_dram |
| c:1 | lab3:memory/server_dram → lab3:stock:MU | company/company_business | company_scope_matches | sourced_company_business / f_dram |
| c:2 | lab3:memory/hbm → lab3:stock:MU | company/company_business | company_scope_matches | sourced_company_business / f_hbm |
| c:3 | lab3:memory/dc_ssd → lab3:stock:MU | company/company_business | company_scope_matches | sourced_company_business / f_flash |
| c:4 | lab3:memory/dc_ssd → lab3:company:KIOXIA | company/company_business | company_scope_matches | sourced_company_business / f_nand |
| c:5 | lab3:thermal/cdu → lab3:stock:VRT | company/company_business | company_scope_matches | sourced_company_business / f_cdu |
| c:6 | lab3:power/ups → lab3:stock:VRT | company/company_business | company_scope_matches | sourced_company_business / f_power |
| c:7 | lab3:compute/gpu → lab3:stock:NVDA | company/company_business | company_scope_matches | sourced_company_business / f_compute |

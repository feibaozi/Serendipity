# 已有三股快照的独立研究登记（2026-11-17）

**完成：** 按用户明确授权登记既有快照，只新增独立研究元数据及工作区内同字节副本。原快照、业务主库、历史报告和新闻路由不变；没有计算样本/收益/统计、调用模型、创建课题、批准计划或启动研究。

## 登记范围与来源

| 项目 | 值 |
|---|---|
| dataset_id | `cn_a_three_stocks_daily_2025_v1` |
| 标的 | 000001、600519、300750 |
| 覆盖 | 2025-01-02—2025-12-31，243交易日，每股243行，共729行 |
| 原快照 | `data/research_lab/baseline-20261116/snapshot.parquet`，143358字节 |
| 原始来源合同 | 同目录`resolved.json`与`manifest.json`，已通过既有L1a快照准入；本轮只复核完整性/身份/Schema，不重复研究算法 |
| SHA-256 | `97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31` |
| 工作区副本 | `data/research_lab/workspace/snapshots/three-stocks-2025-97985bbdca284367.parquet` |
| 独立元数据 | `data/research_lab/workspace/metadata.sqlite`及`registration.json` |

现行执行器只接受工作区内、hash匹配的Parquet。为复用已有合同，不拓宽路径权限、不用软链接或共享可写硬链接，按原字节复制约140KiB。**原文件未改，副本未转换、不复权重写、不重采样。** 源与副本hash、原manifest及resolved内记录一致，复制并非重新生成研究样本。

## 单位、复权与数据能力

| 核对项 | 登记结论 | 限制 |
|---|---|---|
| 成交量 | `volume_unit=lot`，每手100股，沿用原来源合同 | 不做手/股转换；固定成交量比值不受统一单位缩放影响 |
| 成交金额 | CNY千元，沿用原resolved | 固定研究方法不使用amount；现行DatasetCapability没有金额单位专用字段，此语义保留在本记录/preflight中，不自行扩展Schema |
| 复权 | `adjustment=close_times_factor`，收盘价×复权因子 | 不声称已转换成指定基准前复权/后复权价格；共同归一化在收益比值中抵消，不修改原价格或因子 |
| 历史可得时间 | `available_time=unknown` | fetched_at只是采集时间，不能当历史available_at。支持既有事后关联研究，不认证严格历史预测、可交易收益或因果 |
| Schema | 13字段，其中open/high/low/close/volume/amount/adj_factor为7个数值字段 | 模型不可自证数据能力；DataFacts来自可信本地登记 |
| 身份与日历 | 读取stock_code/trade_date两列核对729个唯一股日，与既有三股×243日完整对应 | 只做数据身份/覆盖核对，不生成ratio、return、事件样本、bootstrap或报告 |
| adjustment_verified / quality_ready | 均为true，引用既有L1a通过且字节完全相同的快照准入 | 仅该固定事后研究能力，不等同全市场/全方法质量认证，也不改变available_time未知 |

`DataFacts.version`绑定`sha256:<快照hash>`，source_hash及facts_hash在持久登记来源记录中保留。没有引用旧批准、旧计划或把历史成功报告变成本次研究运行。

## 权限与操作

- **research_allowed=true；external_allowed=false。** 两者分别登记，外发不因页面有模型渠道而自动开放；当前不能凭页面勾选越过数据外发权限。
- 可信本地脚本调用现有`register_dataset`和`register_data_facts`，不新增HTTP登记入口、不修改后端代码或研究Schema、不改变新闻默认路由；协调器本次未启用live。
- 初始化独立研究workspace是本次显式授权的写操作。后续GET不负责初始化或修复；本次没有创建课题，所有提案、模型许可/回执、计划、批准、启动计数仍0。
- 原主库未打开连接，未回查行情表或重新采数。后端59060、前端7964正常读取新目录，无需重启；原播放器/隔离预览未动。

## 正式只读验收

8703直连与5173代理共4次datasets/projects GET均200、一致：一个已登记dataset，研究允许、外发不允许，课题空。1440×1000及390×844浏览器确认目录项、三股/日期、研究/外发“允许/不允许”、空课题和刷新；24次业务请求均GET/200，控制台错误和越界请求0。未填写或提交真实课题、授权、预览及模型请求。

登记后刷新前后整个工作区所有文件hash相同，GET没有写metadata.sqlite或快照。与上轮保护基线比较，34个前后端/路由/原始资产文件hash、业务主库/WAL大小和纳秒写入时间不变；没有做40GB全库checksum。**本次允许并已发生的是独立研究存储新增，不再沿用旧“workspace不存在”的历史状态。**

| 证据 | 内容 |
|---|---|
| [preflight.json](preflight.json) | 复制前Schema、覆盖、完整性、拟登记合同和保护范围 |
| [registration.json](registration.json) | 源/能力合同、字节副本hash、来源记录、零课题/许可/批准计数 |
| [readonly-confirmation.json](readonly-confirmation.json) | 正式API/浏览器读取、工作区前后hash、权限与保护核对 |
| [directory-1440.png](directory-1440.png)、[directory-390.png](directory-390.png) | 正式桌面/手机目录截图，已实际检查 |

脚本：项目根`_tmp/research-lab/register-three-stock-snapshot.py`及`check-registered-lab-directory.py`。前者先inspect冻结后register，发现已有工作区即拒绝，不自动覆盖旧登记；后者只读且浏览器拦截全部写操作。临时脚本均在统一临时目录，持久证据在本目录。未重复55项后端或既有模型/样本验收。

## 下一步与未授予权限

数据登记完成。下一步是限定课题的真实对话交接，但**本轮未授权模型外发/费用，也未将数据external_allowed改为true**。开始前需明确只发送用户文本和目录元信息的外发范围，再由可信登记操作变更许可，并在页面逐次预览/确认预算及显式发送；不得顺带上传数据行。现有元数据准入可以复用，不重算三股样本。

U3完整计划预览、人工确认和明确启动页面尚未施工，U4真实worker未验。研究许可不等于外发许可，更不等于计划批准/计算许可，模型提案依旧不能自动启动。

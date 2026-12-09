# Obsidian 接入共享业务库的合同与证据

2026-12-08。依据[数据库施工 SOP 包9](../../plans/2026-12-08-qdc-platform-database-construction-sop.md)、[原稿 §4⑥、§8⑥](../../2026-12-05-qdc-platform-data-design.md)及[知识库当前 SOP](../../obsidian-personal-knowledge-current-sop.md)。本次只读核对明确的公开隔离路径，并在项目临时目录执行工程夹具。正式库投递关闭，四份核心页仍需审核，private 及后代禁读。

## 当前仍可定位的铜页及原件

复用[获批采纳回执](../2026-12-03-copper-adoption/回执.md)和[PDF 跳页修复回执](../2026-12-03-pdf-page-jump/回执.md)。后者已经收口前者记录的“首次显示第15页”问题，因此本轮不再把自动定位写成尚未修复。

本次只读取 `2026-12-03-clipper-positive/隔离工作库` 内已明确的铜页、固定PDF及基线中六个公开来源文件。

| 核对项 | 当前结果 |
|---|---|
| 铜页 | 当前SHA256为 `c808c6e66bb5f27c1bb87610de9ca09ce5420c444eb7e520f9739e562abdffd3`，与跳页修复后的回执一致。 |
| ZamStats固定PDF | 文件仍在，58页，SHA256为 `054d85b7887dfb04028e09df0d7c661ee7a2800c112578e7644a14d822289bb7`。用现有pypdf读取物理第14页，仍能找到14,532对应文字。 |
| 正文定位 | `#page=14&offset=0,841.92,1` 链接仍在。当前验证了文件和目的地参数，原生阅读器首次加载及异页历史实显复用12月3日证据，本轮未重启Obsidian。 |
| 受保护内容 | 隔离预置手写标记、历史判断及库存待核说明保留。预置片段继续按工程夹具记录。 |
| 固定来源 | 冻结基线明确列出的6个来源文件仍在且指纹全部一致。未递归搜索正式Vault。 |

原采纳为开发者执行用户批准，原生界面为隔离Obsidian 1.12.7。不能将其改记为本轮Agent自主采纳或正式环境验收。铜价数值转载一致与统计口径可比仍是独立结论，库存缺口也仍未补齐。当前核对回执位于项目 `_tmp/qdc-business-db-20261208/obsidian-reuse/current-evidence.json`。

## 现有代码可以复用什么

| 接点 | 实际能力 | 新库对接时应承接什么 |
|---|---|---|
| [obsidian_source.py](../../../backend/app/knowledge/obsidian_source.py) 的 build_obsidian_source_preview | 从已确认且符合资格的证据关系，读取材料并生成确定性Markdown。该函数不写页。 | 已发布新闻版本应沿现有news_id与证据关系进入。保留外部材料版本、时间精度、正文完整性和原件位置。 |
| 同文件 export_obsidian_source | 同内容重复投递返回unchanged。目标正文被手工修改时默认拒绝覆盖。 | 正式入口仍受现行投递范围约束。来源更正先形成新版本或预览，不能对旧材料自动传overwrite=True。 |
| [knowledge_patch.py](../../../backend/app/knowledge/knowledge_patch.py) | 生成段落差异、比较基准与拟改指纹，采纳与原件投递分开。 | 用获准材料及固定图表提出待审差异，继续保留手写与旧判断。本次未执行accept或review采纳。 |
| [live_chart.py](../../../../scripts/obsidian_market/live_chart.py) 的 snapshot | 将完整序列和质量写成固定JSON及Markdown，已存在文件被改会拒绝。抓取时间不参与数据版本，窗口裁剪发生于归档之后。 | 共享库应提供同一观察范围的固定序列、单位、定义和实际版本。继续沿用现有归档及索引。 |
| [qdc_charts.py](../../../../scripts/obsidian_market/qdc_charts.py) | 既有铜、黄金、原油等指标按已登记绑定读取QDC原卷并核包指纹。 | 当前仍是QDC直接读取，并未自动切到新D盘业务库。每个指标需以同值正常样本和修订样本核定后切换。 |

## 当前隔离复验

首轮选取的3个source-preview/export测试失败，原因是旧夹具只INSERT原文，缺少当前repository读取所要求的news_intake_state。完整schema初始化后又暴露旧匹配fixture依赖五列旧表定义。它们是测试构造与实际入口脱节，不能据此认为source导出本身已经通过或直接删掉first_seen检查。

按主代理授权，测试夹具改为初始化真实schema，文章由normalize_news_record和write_normalized_news_records事务步骤写入，观察和active生命周期由正常代码登记。固定匹配回件仍明确属于fixture，未调用模型。既有原文输入、只读预览、摘要不冒充正文、重复投递和手工修改保护判据保留。

- [test_obsidian_source_preview.py](../../../backend/tests/test_obsidian_source_preview.py) 全部7项通过。
- [test_knowledge_patch.py](../../../backend/tests/test_knowledge_patch.py) 中确定性非写入预览及既有来源冲突两项通过。
- HTTP测试在沙箱事件循环socketpair处挂起后，沿限定命令转沙箱外独立临时库完成。原挂起测试进程已按本轮专属命令行核对并结束。
- 本轮未启动正式Vault写入、图表服务、新闻调度、知识采纳或任何模型调用。

这组证据证明既有材料预览与投递保护组件可复用。它尚未证明新业务库产物已贯通到正式个人知识页。

## 本轮完成的最小衔接

1. **共享日线接入现有固定图表入口。** `live_chart.snapshot/serve`新增明确的`source_mode=published_daily`与`published_selection={publication_id,symbol,start,end,column}`，数据库仍由原database参数指定；不另加路径层。只接受stock_daily_volume/stock_daily_close，证券、日期和列必须属于已发布范围。成交量单位为共享日线合同的股；收盘使用“来源原值”，未虚构人民币口径。铜图及其他既有绑定保持原样，不把股票冒充铜价。
2. **QDC版本元数据进入材料预览。** repository依据实际news_id读取qdc_news_version，绝不以外部材料当前指针替换旧材料元数据。预览明确保存publish_precision、available_time、available_rule、source_timezone、body_completeness。日精度来源不伪造published_at；有字节且完整性unspecified时可读保存的正文，但质量为body_available而非full_text。as_of还受first_seen和available_time约束。该按日预览不证明盘中可得。
3. **版本与手工内容保护沿用现有机制。** 固定JSON/Markdown及索引继续复用。相同观察值和定义即使发布批次改变也复用图表版本；真实值或定义变化形成新版本，旧JSON字节不变。批次ID及输入指纹保留为来源信息，不把抓取/登记时间当成指标变更。材料导出和采纳规则未放宽；完整性未声明的材料只证明可预览，正式资格仍按原规则判断。

## 本轮验证与实测入口

- 来源预览/export完整测试7项通过（`test_obsidian_source_preview.py`，独立临时库）。新增真实QDC ingest夹具核日精度、可得日期、unspecified正文、同来源更正后旧news_id仍保留旧元数据。其匹配/审阅回件是明确固定工程夹具，不代表角色真实自主审核。
- `tests/test_published_daily_charts.py`通过，覆盖同值不同批次复用、数值变化另存、旧图字节保留、列不符及超出发布范围拒绝。这些变更只发生在临时SQLite，不改D盘真实发布。
- 当前D盘`daily-pilot.sqlite`第1发布批次的600519.XSHG九月21行，已沿snapshot生成隔离固定图。21个日期和成交量逐项等于read_daily同批次原值；首日3266400股，末日3833000股。重复读取指纹不变，固定文件字节未变。固定图指纹为`624550fc647db26faf93354bf1a71e1a15c39a43024224cfa45fea6703bbb891`。
- 已沿真实serve入口，在自动分配的本机临时端口核`/data/stock_daily_volume?window=all`、`/chart/stock_daily_volume`及`/echarts.js`全部200，数据21行且HTML模板完成替换。测试服务随后关闭。本轮未做浏览器视觉验收或Obsidian内嵌实显。
- 隔离产物：项目`_tmp/qdc-business-db-20261208/obsidian-reuse/published-charts`；核对回执`published-chart-evidence.json`和`published-chart-http.json`。选择文件`published-selection.json`由工程验收明确指定，不是角色选择研究数据的证据。

正常CLI入口（端口需选择未占用值；示例不作为后台已启动声明）：

```powershell
.venv/Scripts/python.exe -m scripts.obsidian_market.live_chart --source-mode published_daily --database "D:/数据/SerendipityDATAbase/daily-pilot.sqlite" --published-selection "_tmp/qdc-business-db-20261208/obsidian-reuse/published-selection.json" --archive "_tmp/qdc-business-db-20261208/obsidian-reuse/published-charts" --library "v2/frontend/node_modules/echarts/dist/echarts.min.js" --port 8897
```

然后访问`http://127.0.0.1:8897/chart/stock_daily_volume`。这是股票成交量隔离观察入口，不是铜价切换或正式Vault投递。

## 仍待正式范围验收

原铜页、固定PDF和保护区的历史真实证据可复用；当前新代码以工程夹具、真实已发布日线只读数据、隔离HTTP及下节浏览器视觉核验。它没有证明新材料已正式采纳、铜指标已切换共享业务库、Obsidian内嵌实显或正式个人知识页已交付。

正式Vault投递、批准正文采纳及原铜图读源切换均未执行，仍受知识库现行范围及用户批准边界约束。本轮没有模型调用、研究方法重算、正式Vault读写或新建实际采纳。包9可独立接入已完成，正式知识页交付仍待具体获准范围。

## 浏览器视觉补验

2026-12-08。沿上述既有CLI启动临时本机8897服务，复用原固定图，没有重新导入或执行研究。CUA在正常`/chart/stock_daily_volume`页面实见折线、日期轴、成交量轴与“600519.XSHG 日成交量 · 股”。近1年及改选完整历史均显示21点、共享业务库来源、截止2026-09-30、固定版本624550fc647d及有效数据距今69天；末点3,833,000股，与原固定快照相同。切换后图形和末8点文本仍完整，无空白图或单位错置。

浏览器截图已在施工对话中观察；结构化回执为`_tmp/qdc-business-db-20261208/obsidian-reuse/published-chart-visual.json`，HTTP日志保留该次窗口请求200。验后关闭临时标签与精确拥有的服务PID61736，其他隔离工作台不受影响。此项证明浏览器直接展示已发布共享日线图；不是Obsidian应用内嵌或正式个人知识页验收。

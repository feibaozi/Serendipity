# M3独立量比描述与安全发布验收（2026-11-17）

范围：独立描述计算/报告/工作器分派/安全发布/只读结果消费。仅合成材料与既有成功回执；未调用模型、未重算真实三股、未连接正式库、未修改正式数据或新闻路由、未重启正式服务；外发关闭。

## 新合同

- spec只接受固定description/retrospective、20日量比定义、ratio_only、linear插值及范围/可得时间声明；不接受threshold/horizon/bootstrap/seed或未知字段。
- observations.parquet仅stock_code/trade_date/value（倍数），空结果保留类型；result.json逐股记录coverage/分位统计，采用独立daily_metric_description_result_v1。
- bundle为research_description_bundle_v1，使用observation_count，不伪造findings/sample_count/groups/event/outcome/差异或收益区间；n=0统计null，n=1不宣称稳定。
- 报告具有定义/时点/范围、覆盖表与计数图、逐股统计/分位概览、限制及来源指纹。动态内容转义，无脚本/外链，读取时继续使用沙箱iframe/CSP。
- 描述产物精确限定report.html/result.json/bundle.json/observations.parquet；先校验普通文件/无符号链接、文件集和限额、观测/统计/来源/报告一致性，再原子发布与终态hash。原关联法仍为其四产物。
- 描述GET只验证冻结JSON/归属/批准/attempt/输入及产物hash，不读取观测行、不重算。观察列引用真实Parquet SHA256，统计引用真实result SHA256和JSON pointer。公开下载仍仅report/result/bundle。
- 计算可用不等于平台可启动：目录calculation_available=true；描述plan_entry_available/execution_available仍false，M4未接。不创建真实计划/批准。

## 验收结果

83项通过（24.84秒）：25项描述/发布纯合成、4项描述执行/只读消费者，以及受修改执行器、关联读端、历史资产和方法准入的定向回归。[JUnit](tests.xml)

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m pytest v2/backend/tests/test_research_lab_description.py v2/backend/tests/test_research_lab_description_execution.py v2/backend/tests/test_research_lab_execution.py v2/backend/tests/test_research_lab_live_result.py v2/backend/tests/test_research_lab_history_assets.py v2/backend/tests/test_research_lab_method_admission.py -q -p no:cacheprovider --basetemp=_tmp/research-lab/metrics-m3-final --junitxml=v2/docs/audits/2026-11-17-research-lab-metrics-m3/tests.xml
```

| 场景 | 核验结果 |
|---|---|
| n=0 / n=1 / n=5（逐股） | 统计null/单值/手算分位数正确；不会要求未来价格有效 |
| 缺日期 | 使用原日历，不把缺失窗口挪到其他交易日 |
| 排除守恒 | 每股有效＋历史不足＋无效量窗口＝候选日历数 |
| 单位/定义 | 倍数，不是百分数；定义/样本口径/范围引用绑定 |
| 观测/统计/来源/报告篡改 | 拒绝，未发布成功目录；重复键、非法日期、非有限值也拒绝 |
| 额外或符号链接产物 | 拒绝，不扩大白名单 |
| 成功复用/取消/坏快照 | 同指纹复用；取消/失败不作科学结论，不发布成功报告 |
| 只读消费者 | 固定隔离计划/批准回执与实际合成attempt绑定；GET不执行、不读观测行或写状态；原报告字节一致 |

测试固定交接回执是隔离读端夹具，不意味着已验证M4人工确认/启动工作流。旧执行测试夹具原来缺少M2新增定义冻结字段，本轮统一使用现行FIXED；不恢复旧spec兼容层。旧不支持描述的断言改为拒绝不完整描述spec，不放宽参数校验。浮点核验使用通用1e-12舍入容差，不补数值、不改变指标公式。

## 实测资源与复现材料

| 合成任务，2股 | 总观测 | elapsed_seconds | peak_rss_bytes |
|---|---|---|---|
| 21日正常量 | 2（每股n=1） | 1.393 | 102043648 |
| 25日量为0 | 0 | 1.317 | 101945344 |
| 25日正常量 | 10（每股n=5） | 1.386 | 101937152 |

三组价格/factor均为缺失值，只作为计算边界输入，不冒称已通过现有受控登记。实际工作器沿用120秒/2GiB/256MiB/单线程限制；没有新并发池、模型token或费用。此处不是大规模吞吐/长时压力结果，本轮没有新增超限大文件压测。

[synthetic-workers](synthetic-workers/)保存本批合成快照、resolved、attempt和产物（21日组还保留只读消费者所需的合成元数据）；复制前后逐文件hash一致。它们是明确的验收资产，不是正式研究数据。原始attempt中的目录保留运行来源，仅作记录，读取按可信根/ID定位。

前端`npm.cmd run build`通过；[浏览器脚本](check-page.py)只起本机临时静态服务，以固定GET响应复用归档报告，不启动研究、不写状态、不访问正式后台/外网。1440/390px共16GET，无脚本/页面异常/横向溢出，原报告及来源链没有关联法字段或undefined。[回执](browser.json)、[桌面](report-1440.png)、[手机](report-390.png)。数据目录要求后端明确上报新描述计算能力，防止旧服务被误显示为已就绪；未重启正式服务。

pytest三条已有配置/依赖警告及构建大chunk提示仅记录，不扩展优化。本轮所有模型调用为0。

## 保护与待办

[protection.json](protection.json)：36份正式研究文件大小/SHA256完全一致；主库及WAL大小/mtime一致，未连接主库或全量hash约40GB业务库。临时合成副本/pytest目录归档后定向清理；旧失败记录、模型回执、播放器及在用预览不动。

下一步M4显式描述意图、方法准入冻结、计划预览/人工批准/明确启动的最小交接；再M5整体收口。当前不自动重新批准或启动，旧批准继续受代码指纹失效守卫保护。正式重启及只读加载确认仍待后续安排，不制造真实活动。

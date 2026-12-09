# M1指标抽取定向验收（2026-11-17）

仅合成计算，不调用模型、不连接正式数据库、不重算真实样本、不重启服务。外发保持关闭。

## 改动

- `v2/backend/app/research_lab/metrics.py`：三项不可变定义及独立量比/收益计算、阈值谓词。
- `v2/backend/app/research_lab/baseline.py`：按stock/date取两个指标有效总体的交集；原分析/分块统计不变。
- `v2/backend/tests/test_research_lab_metrics.py`：34项合成验收，内含抽取前算法作为测试oracle，生产不保留旧路径。
- 原`test_research_lab_baseline.py`七项定向回归未改。

## 命令及结果

工作目录为项目根目录，Python使用`C:/veighna_studio/python.exe`：

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m pytest v2/backend/tests/test_research_lab_metrics.py v2/backend/tests/test_research_lab_baseline.py -q -p no:cacheprovider --basetemp=_tmp/research-lab/metrics-m1-pytest --junitxml=v2/docs/audits/2026-11-17-research-lab-metrics-m1/tests.xml
```

TDD首次：新模块不存在，收集失败（ModuleNotFoundError），未先改生产代码。实现后37通过；补四组多股合成错位/非法值/输入不变对照后，最终**41 passed，4.47s**，见[JUnit](tests.xml)。两条警告为已有cache_dir配置及pytz弃用；无新依赖，无云端token/费用。未测资源峰值或大数据性能，不冒称已验。

| 观察 | 固定预期 | 结果 |
|---|---|---|
| 0/20/21/25/26/30日 | 量比过去20日排除当日；收益向前5日；结构边界独立 | 通过 |
| 两股各30有效日 | ratio20行、收益50行、关联10行 | 通过 |
| 未来价格/factor无效 | ratio保持20行，末5日保留，仅对应收益排除 | 通过 |
| 无效成交量 | 量比排除，独立收益不受影响 | 通过 |
| 日历缺行/多股乱序 | 不压缩时间、不跨股污染、不修改输入 | 通过 |
| 阈值与单位 | 恰2为事件；量比倍数、收益百分数 | 通过 |
| 旧关联等价 | 表值/顺序/类型/排除计数一致；四固定随机种子补测 | 通过 |

数值范围按既有日频材料合同；没有新增极端浮点溢出处理或扩展数据类型支持。ratio无效不当作false。

## 正式数据保护

前后只读枚举并hash`data/research_lab`全部36份文件；大小/SHA256一致。业务主库及WAL仅比较大小/mtime，未连接或全量hash约40GB主库；一致。对比摘要见[protection.json](protection.json)。测试临时目录在归档JUnit后定向清理，既有播放器/预览/原始模型回执不动。无创建/批准/启动/登记或外发操作。

M1只建立可被描述法消费的独立总体，**不是描述法执行完成**。M2—M5及持久定义引用/API/方法准入未实现；代码变化仍须遵守既有批准指纹失效守卫。后续按专项28.61/28.62推进。

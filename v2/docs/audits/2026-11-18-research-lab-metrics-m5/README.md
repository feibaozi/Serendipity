# M5整体隔离收口（2026-11-18）

本轮不修改生产代码，不调用模型/工作器、不重新计算合成或真实指标、不访问正式服务、不重启或改正式数据。只复核已有验收证据，补跨层绑定负例。

## 已有证据

[evidence.json](evidence.json)记录M1/M2/M3/M4历史JUnit分别41/135/83/140项且无失败；这些用例重叠，未在本轮重跑，不加总为新增测试数。复核M4归档交接的2项输入/4项产物SHA256，以及resolved中24个研究模块代码hash与当前实现一致。没有重建报告、补签批准或修改原始资产。

## 新增6项定向检查

- 原成功交接可读取独立描述结果和原HTML，hash与来源链一致，外发仍false；读取前后副本hash不变。
- 在五份独立合成副本中，分别替换plan_hash/approval_id/source_hash/admission_hash/budget_hash，并有意重算resolved输入hash、执行fingerprint和运行记录，保持外层完整性自洽。
- 五例均被`description plan binding mismatch`拒绝，证明不仅依靠外层文件hash，还核对冻结计划/批准/准入/预算；拒绝后不改副本状态。
- 显式禁止execute、模型send、读Parquet数据行以及ResearchWorkspace初始化，防止验收隐式触发计算或修复。

最终 **6 passed，2.90秒**，见[tests.xml](tests.xml)。首轮测试定位归档时漏了v2目录，改正测试路径后通过；没有生产修复或校验放宽。两条既有pytest配置/依赖警告仅记录。

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m pytest v2/backend/tests/test_research_lab_metrics_closeout.py -q -p no:cacheprovider --basetemp=_tmp/research-lab/metrics-m5-closeout --junitxml=v2/docs/audits/2026-11-18-research-lab-metrics-m5/tests.xml
```

## 保护与范围

[protection.json](protection.json)：36份正式研究文件大小/SHA256一致；主库/WAL大小/mtime一致。没有连接主库、全库hash或正式服务请求；外发关闭、0模型/0工作器/0真实重算。原始M1—M4归档资产未改，只在项目_tmp创建负例，归档测试报告后定向清理副本。旧播放器、真实失败记录、模型回执和在用预览保留。

M1—M5这一批次的限定实现/隔离验收收口，**不是整个实验室或正式上线验收全部完成**。下一步另行正式重启/GET与页面联合确认，不提交预览/确认/启动；真实描述模型质量、真实来源确认/登记/新计算仍须单独授权。更丰富方法、ML/多Agent、跨模块消费、跨进程锁与大规模性能属后续方向，Obsidian内部迭代继续暂缓。

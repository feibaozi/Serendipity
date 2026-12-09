# M4描述计划、确认与启动验收（2026-11-17）

仅固定理解回执、独立合成资料/存储与受修改消费者定向回归；没有调用模型、开放外发、重算真实三股、修改正式数据/新闻默认路由或重启正式服务。

## 合同与实现

- DescriptionProposal独立于关联类型，只含population/metric和目的/模式等理解信息；没有signal/outcome/decision_time，量比本身没有阈值。不支持的参数/预测目标不偷偷改成描述。
- 同次Schema/Prompt与窄适配支持描述，metric补充/来源引用/required_turns及追问收敛可用；目的未定仍需确认，不要求收益目标或交易时点。本轮不验证真实模型生成质量。
- 描述预览重读可信登记/来源/能力/快照，只冻结原有事实，不扫描补造。MethodAdmission增加registration_ref，随plan_hash冻结source/profile/scope/definition/预算/代码。
- 沿用原预览、人工确认、明确启动三个POST；无新审批/执行服务，没有自动批准或启动。每批准最多一次，失败不自动重试。
- resolved.plan_binding绑定plan_hash/approval_id/source_hash/admission_hash/budget_hash，并纳入执行输入hash/fingerprint；描述结果/取消读端必须验证，不接纳未绑定的假批准拼接。
- 页面使用明确的描述/关联类型，描述不显示不存在的阈值、收益或bootstrap字段；变更后批准失效、启动禁用，原成功报告仍可读。

## 定向验收

**140 passed，37.01秒**，见[JUnit](tests.xml)。其中20项M4新增，其他为被修改的理解、计划、启动、描述结果和取消/只读消费者回归；不重复真实样本或真实模型验收。

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m pytest v2/backend/tests/test_research_lab_description_plan.py v2/backend/tests/test_research_lab_understanding_v2.py v2/backend/tests/test_research_lab_intent_contract.py v2/backend/tests/test_research_lab_u3_plan.py v2/backend/tests/test_research_lab_u3_start.py v2/backend/tests/test_research_lab_flow_v2.py v2/backend/tests/test_research_lab_description_execution.py v2/backend/tests/test_research_lab_method_admission.py v2/backend/tests/test_research_lab_run_cancellation.py v2/backend/tests/test_research_lab_dialogue_u2.py -q -p no:cacheprovider --basetemp=_tmp/research-lab/metrics-m4-final --junitxml=v2/docs/audits/2026-11-17-research-lab-metrics-m4/tests.xml
```

| 检查 | 结果 |
|---|---|
| 21日、旧关联quality_ready=false | 描述可编译/准入，未借26日门槛 |
| 无收益目标/交易时点 | 类型不要求、页面无强制槽位，不追问outcome/decision_time |
| 未定目的、metric追问 | 保留未决；最新补充有据才收敛，不机械重开旧问题 |
| 建议值、未知指标/参数、预测、错误method、伪造引文 | 阻断或拒绝，不自动改写为已支持方法 |
| 预览/确认/启动 | 三个显式动作；预览与确认的执行调用数0，明确启动后1次 |
| 错plan_hash或confirm_start=false | 拒绝，无派发 |
| 对话/预算/代码/登记/快照/能力/来源变化 | 只读显示失效；启动拒绝，不新增批准或启动记录 |
| 真实合成计算→报告 | plan_binding与批准/来源/预算/准入对应；报告原字节、产物引用及来源链一致 |
| GET | 独立研究库前后hash/字节不变，不执行/重算/修复，不读取观测行 |
| 未绑定描述回执 | 旧M3手拼合成批准夹具改为拒绝；不篡改旧报告或补签，不影响正式历史关联产物 |

构建通过；三条既有pytest配置/依赖警告和前端大chunk提示仅记录。

## 浏览器与真实消耗

[浏览器脚本](check-page.py)临时启动本机静态服务，转发至**真实本机ASGI API**，API只指向全新合成研究库。仅允许本项目的plan-preview/plan-confirmations/start三个写入口，外网和其他写操作拒绝；使用明确的固定历史理解回执，没有模型授权/请求。

最终29GET、恰3POST、1次合成工作器调用，桌面1440/手机390通过。[browser.json](browser.json)保存完整步骤、原计划和批准指纹；[预览](preview-1440.png)、[失效提示](stale-390.png)、[桌面结果](result-1440.png)、[手机结果](result-390.png)可查。

21日单股n=1，耗时1.399秒，工作器peak_rss_bytes=101842944（约97.1MiB），0模型调用/费用；沿用120秒/2GiB/256MiB/单线程/最多一次。预算在内存中改为119秒后，手机页面批准失效、启动禁用，原报告继续只读可见，GET前后库hash相同。没有新增大规模或长时压力测试。

[synthetic-handoff](synthetic-handoff/)保存当前合成快照、登记/固定理解、计划/批准/运行及报告，复制前后逐文件hash核对一致；它不是正式研究数据，固定理解不能作为真实模型质量验收。

## 发现与处理

1. 旧理解合同要求关联字段；先观察固定描述回执被拒，再实现独立类型/编译分支。旧测试替身的_publish/_validate_stage缺少M3已增加的method参数，仅修正替身签名，不放宽业务校验。
2. 旧Windows状态读写竞争导致一次合成任务PermissionError；共享删除句柄试验仍失败。最终同进程RLock互斥JSON读写，保留原子替换，没有任务重试/状态修复。持有读句柄并发写入及原合成运行取消测试通过。只保证当前单后端进程，不冒称分布式/跨独立CLI锁。
3. 原失败留作[工具回显摘录](failure-observations.md)，不冒充已保留原字节文件，不将后续成功改写为原失败成功。正式旧失败回执未动。

## 保护与后续

[protection.json](protection.json)：36份正式研究文件大小/SHA256完全一致，主库/WAL大小/mtime一致；没有连接主库、全库hash或正式服务访问。合成交接归档后只清理本轮_tmp副本；原模型回执、真实失败、旧播放器及在用预览保留，外发关闭。

下一步M5只补新增链路必要缺口，再另行正式重启/只读联合确认。新版尚未正式加载；真实模型描述理解质量、真实登记/计算和自然活动仍未验，不能宣称实验室全部完工。

# 正式描述计划唯一显式启动与结果验收

日期：2026-11-18。结论：按用户授权显式启动一次，成功；运行记录、描述报告、结构化结果、来源链及页面通过，无重试/重批或模型调用。

## 启动前冻结核对

| 项目 | 值 |
|---|---|
| project_id | `d40ac1b2ffb7cc389e3092a844720900` |
| approval_id | `06de9ec47e334ac5a25444bcab78ff8c` |
| plan_hash | `1fcd6f4f1983e3faa1a846ae0395425c0a68dab9cb25dbdf660b380dcac5a485` |
| source_hash | `926a0c3bba1f83894d18c56eb70be7364975b344a5f5f0ed0d41dd3290fa8d31` |
| handoff_hash | `4e0d7b86955055529b5e31c32cea896bb30eb7d5ad5f054b09b2fb54ae0c1d45` |
| 快照SHA256 | `97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31` |
| 执行代码 | `b78f36beb8ee6d0851193d4dbbffa4756fe2f3e6501545536c996a7dbb8da251` |
| 固定预算 | 120秒、2 GiB进程提交内存、256 MiB产物、1线程、最多1次显式启动、模型调用0、禁止外发 |

启动前实际核对正式完整计划、自hash、当前人工批准is_current=true、预算hash、source/facts/快照/登记清单、D01归档回执与Context/引文/交接证明，均与用户确认版一致。本课题无历史启动记录，can_start=true。没有重新预览、重新批准、修改来源或模型请求。

## 唯一执行结果

- 仅1次`POST /api/v2/research-lab/projects/{project}/start`，confirm_start=true；HTTP约2.209秒，worker 1.992秒，采样RSS峰值103370752字节（约98.6 MiB；RSS采样不是精确提交内存峰值）。
- attempt_id：`b33d2317316f44969b6268f3de9a820f`，status=succeeded。
- fingerprint：`056278e9aae47747907fdff3d68bfb7efbf02093f68f495b39c7526cffe7c8f9`。
- model_calls=0，实际计算一次，无重试、回退、重批或服务重启；成功后只读核对，未为验收再计算指标。

| 股票 | 日历候选 | 有效观测 | 历史不足 | 无效成交量窗口 | 均值（倍） | 中位数 | Q25 | Q75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 000001 | 243 | 223 | 20 | 0 | 0.996281 | 0.911560 | 0.709978 | 1.158122 |
| 300750 | 243 | 223 | 20 | 0 | 1.019349 | 0.914438 | 0.735078 | 1.155660 |
| 600519 | 243 | 223 | 20 | 0 | 1.008549 | 0.932964 | 0.749945 | 1.185330 |
| 合计 | 729 | 669 | 60 | 0 | 不汇总未定义权重的均值 | — | — | — |

以上仅转录本次冻结result.json，不是额外计算。描述按ratio自身有效性，不要求未来收益，因此比原关联法654观察多15（每股保留最后5日）；不是旧计算错误或本轮重新跑了关联法。当前仅descriptive_result/探索性描述，不判断收益、预测、因果或稳定规律。单位为倍数、分位数线性插值且不是置信区间，历史available_at仍unknown。

## 产物与来源链验真

| 产物 | SHA-256 |
|---|---|
| report.html | `65c513b84bb7258c22a8be41aac4a5efc0aa08d12f163b80610f645962709159` |
| result.json | `8c844cda1a907385e74acebe3eaec4d3ea7c07c4cfec0c50fc7f76252f8355ef` |
| bundle.json | `97d39a75d5281dddafdcde33af27f14ba6fed6a243a04e24ae4536b16cd4f85a` |
| observations.parquet | `3ae6c2fbca1d4d60378df7d874b1c56b789005799abdef99eb89f775102440e7` |

实际attempt/输入hash/四产物hash、resolved.spec/代码/快照与批准计划一致；resolved.plan_binding精确绑定plan_hash/approval_id/source_hash/admission_hash/budget_hash。通过现行只读结果接口核验报告bundle/source_ref与已发布结果一致，observations仅检查Parquet元数据为669行及三字段stock_code/trade_date/value，不重跑分析。

8703/5173结构化结果响应相同，原报告字节hash相同，CSP sandbox及no-store正确。启动前/后计划和运行、结果与报告共8次GET；随后桌面1440/手机390页面32业务GET通过，无页面写请求/异常/横向溢出。页面展示本次attempt、669观察、描述专用字段，报告覆盖图/分位图两个SVG非空；结构化结果及来源链的批准/计划/attempt/执行/来源/快照/代码引用一致。Browser plugin not available，使用Playwright Chromium。只验新增真实描述结果，不重复旧关联报告或既有模型验收。

## 写入范围与当前停点

- 仅在flow_v2_starts新增本approval的一条成功运行记录（含真实attempt绑定）；旧行及其他研究表行不变，当前4计划/4批准/3启动。
- 仅新建`workspace/runs/b33d2317316f44969b6268f3de9a820f/`下8文件（attempt、resolved、原字节输入副本、worker.log及published四产物）；正式40→48文件，旧文件除授权metadata.sqlite外hash/大小不变。
- 原来源、许可、课题数据引用、批准、模型回执及原失败/报告不覆盖，external_allowed=false；业务主库/WAL大小mtime与研究代码不变，未连接业务主库，播放器保留。
- 当前批准仍可核验，但这次启动资格已使用，runs.can_start=false且页面启动禁用。冻结approval.execution_started=false是原审批内容，实际完成与否看独立运行记录，不能据此误报尚未执行。

描述法“真实理解验收→归档回执受控交接→独立正式课题→人工确认→唯一显式计算→报告/结果/来源链”这条限定路径已完成，不再重复启动或要求重验。完整实验室的自主深化、多方法/建模等后续范围仍未完成，不能把这次描述统计当作发现投资规律。

证据：[启动前核对](preflight.json)、[唯一请求](request.json)、[运行回执](execution-receipt.json)、[resolved](resolved.json)、[结果](result-detail.json)、[运行回读](final-readback.json)、[产物核验](verification.json)、[页面](browser.json)、before.json/after.json及report/source截图。

查看：[正式实验室](http://127.0.0.1:5173/?tool=research-lab)→当前课题→三股事后描述课题→查看本次报告；[原报告只读地址](http://127.0.0.1:8703/api/v2/research-lab/projects/d40ac1b2ffb7cc389e3092a844720900/runs/06de9ec47e334ac5a25444bcab78ff8c/artifacts/report.html)。

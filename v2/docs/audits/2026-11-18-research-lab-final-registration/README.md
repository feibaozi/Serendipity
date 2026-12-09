# 三股材料最终登记验收

日期：2026-11-18。按用户对新预览的明确批准提交一次最终登记，成功后仅GET核对。已登记，不代表批准或启动研究。

## 已批准身份核对

| 项目 | 精确值 |
|---|---|
| material_id | `material_782d42b97816985506c5924f8b23c19870999cc6b892106704acda429f37e1c5` |
| 材料/快照SHA-256 | `97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31` |
| source_hash | `926a0c3bba1f83894d18c56eb70be7364975b344a5f5f0ed0d41dd3290fa8d31` |
| preview_hash | `680b09d031b3581b99f19c1fec615eff5ebaede306193ef517202fc238f7a6d7` |
| request_hash | `0178579ab10a72da84dc80e037467babb8ac9b3928159f1dcf14f1319772d5b4` |
| dataset_id | `dataset_bc18031f523c06e539d8a845a54925407f0341d9084f602185b5e78dc5ed6d41` |
| 操作归属 | hexi；请求完整spec/材料/预览hash与本人绑定一致 |

提交前已核对材料清单自hash、实际材料字节、预览自hash、来源/facts指纹、请求binding_hash及owner、原symbols/calendar/calendar_basis、拟dataset派生。正式GET读回与上一轮已审阅预览完全一致，未发现变化；未生成新预览或改声明。最终登记POST内部仍执行现行流程必需的有限质量/完整性检查，不是指标或研究重算。

## 操作与回读

- 仅1次`POST /api/v2/research-lab/registration-confirm`，明确confirm_registration=true，使用以上精确material_id/preview_hash/request_hash；无自动重试，耗时约0.103秒。
- 本轮共7次GET：提交前预览1次；提交后8703/5173分别读取新数据详情、新预览和数据目录，共6次，直连与代理一致。
- 新条目registered=true，来源confirmed/research_allowed=true、external_allowed=false；原unknown历史可得时间和仅事后研究限制不变。保存登记清单confirmed_by=hexi，registration内容与原批准预览完全一致；新快照hash一致。
- 描述法与关联法仅结构准入通过；没有计算有效样本/指标、解释研究结论、批准计划或启动工作器。数据登记不是外发许可。

## 精确写入范围

新增：
- `workspace/registrations/dataset_bc18031f523c06e539d8a845a54925407f0341d9084f602185b5e78dc5ed6d41.json`
- `workspace/snapshots/97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31.parquet`（143358字节原字节副本）

修改：独立研究`workspace/metadata.sqlite`仅在flow_sources和flow_v2_facts各增加本dataset一条。原两表行完整保留，其他表行完全不变。已登记来源由1变2，不自动替换旧来源或课题引用；仍3计划/3批准/2启动。

原38文件除上述授权写入的metadata.sqlite外，其余hash/大小一致；现在40文件。研究代码hash与业务主库/WAL大小/mtime不变，未连接业务主库，不以SHM元状态证明无写。所有来源外发false，旧课题/session/计划/批准/运行/报告/失败/模型回执均保留，无模型、研究重算、新计划或启动；临时播放器保留。

## 当前停点

三股新版受控来源登记闭环已完成，不重复来源审阅/登记验收。没有自动将旧课题切到新dataset；后续描述理解、计划预览、人工确认和明确启动均需另行安排/授权。真实描述模型质量及正式描述执行尚未实测，整个实验室未完工。

证据：[提交前核对](preflight.json)、[精确请求](request.json)、[正式响应](response.json)、[回读](readback.json)、[写入范围核对](verification.json)、[before](before.json)、[after](after.json)、[本次授权](authorization.json)。可在[正式实验室](http://127.0.0.1:5173/?tool=research-lab)→数据能力→已登记数据查看新条目；原旧条目继续保留。

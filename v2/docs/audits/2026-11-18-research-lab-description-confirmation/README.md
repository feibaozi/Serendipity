# 正式描述计划人工确认：已批准，未启动

日期：2026-11-18。用户明确批准28.74精确计划的人工确认，本轮不含执行授权。

## 核对与结果

| 项目 | 冻结值/状态 |
|---|---|
| project_id | `d40ac1b2ffb7cc389e3092a844720900` |
| plan_hash | `1fcd6f4f1983e3faa1a846ae0395425c0a68dab9cb25dbdf660b380dcac5a485` |
| source_hash | `926a0c3bba1f83894d18c56eb70be7364975b344a5f5f0ed0d41dd3290fa8d31` |
| handoff_hash | `4e0d7b86955055529b5e31c32cea896bb30eb7d5ad5f054b09b2fb54ae0c1d45` |
| approval_id | `06de9ec47e334ac5a25444bcab78ff8c` |
| execution_code_ref | `b78f36beb8ee6d0851193d4dbbffa4756fe2f3e6501545536c996a7dbb8da251` |
| 固定预算 | 120秒、2 GiB、256 MiB产物、1线程、最多1次显式启动、0模型调用/禁止外发 |
| 批准 | confirmed_by=hexi、is_current=true，预算hash与冻结计划一致 |
| 运行 | 本课题items=[]、execution_started=false，无启动记录 |

提交前核验保存计划自hash、当前正式GET完整计划、来源/能力/快照字节及登记引用、回执证明自hash及真实原答/引文/原授权、归档SQLite hash、当前执行代码与预算，全部与已审阅内容一致；没有重建计划、修改理解或重问模型。

仅1次`POST /api/v2/research-lab/projects/{project}/plan-confirmations`，expected_epoch=0、confirm=true，无自动重试，约0.078秒。提交前2GET核对计划/空运行，提交后8703/5173各读计划/运行/课题，共6GET，直连与代理一致；总8GET。没有调用start/plan-preview、模型或工作器。

计划是不可变的原预览，内部approved=false仍表示模型/编译器未授予批准；实际人工批准以独立approval记录及is_current=true为准。课题status=approved，can_start=true仅表示满足后续显式启动条件，**不表示已经运行或本轮获准启动**。

## 写入范围与保护

仅独立研究metadata.sqlite：flow_v2_approvals新增本批准1行，目标flow_sessions仅status从awaiting_confirmation变approved；其他所有表行及旧课题行完全不变。当前4计划/4批准/2启动，新课题启动0。

正式40文件除授权写入的metadata.sqlite外hash/大小不变，无新增正式文件；旧数据引用/原快照/报告/失败/模型回执均保留，来源/能力行不变，external_allowed=false。主库/WAL大小mtime及研究代码指纹不变，未连接业务主库。无模型调用、Parquet行扫描、研究重算、批准替换或执行；未重启服务或重复页面/模型验收，播放器保留。

下一步若用户另行明确授权，才可按本approval显式启动一次；启动前再次核对计划/来源/回执证明/代码/预算，有变化即暂停，不自动重批或重试。

证据：[提交前核对](preflight.json)、[精确请求](request.json)、[批准](approval.json)、[只读回读](readback.json)、[验证](verification.json)、[授权范围](authorization.json)、before.json/after.json。

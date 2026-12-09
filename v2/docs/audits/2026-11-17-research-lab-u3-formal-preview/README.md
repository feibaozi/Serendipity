# 当前课题正式计划预览（2026-11-17，待人工审阅）

后续追加：用户已审阅并明确授权人工确认，指纹/预算未变，现为1计划/1批准/0启动；见[正式确认记录](../2026-11-17-research-lab-u3-formal-confirmation/README.md)。以下待审阅文字保留本预览时点，原plan.json及hash不覆盖。

**仅生成正式未批准计划，尚未人工确认或启动。** 按用户本轮授权，经正式5173页面对现有课题提交一次plan-preview，复用已存成功理解和登记快照。未调用模型、取数、计算样本/收益/区间或报告，未提交plan-confirmations/start。

## 审阅摘要

| 项目 | 正式计划 |
|---|---|
| 课题 | `f278c91a20bd4af58edae78deaad8f2d`，epoch1，复用当前成功理解；无重复用户补充或模型请求 |
| 数据 | `cn_a_three_stocks_daily_2025_v1`，000001/600519/300750，2025-01-02—2025-12-31，243日/729原始股日；当前有效分析样本数未计算 |
| 研究目标 | 收盘后识别放量与后续收益的事后关联；探索性，不做预测、因果或交易执行检验 |
| 信号 | 信号日前20交易日成交量算术均值，不含信号日；当日成交量>=该均值2倍 |
| 结果 | 信号日复权收盘到第5个后续交易日复权收盘收益，不减基准；复权沿用close×factor |
| 注册方法 | daily_volume_association_v1；三股等权的放量组与非放量组后续收益均值差，不是因果效应或交易策略盈亏 |
| 方法默认 | 共享日期10日移动块、1000次bootstrap、95%区间、至少900有效抽样、种子20261116；以上为待人工确认的固定方法默认，不是本轮已经计算的结果 |
| 缺失/边界 | 不完整窗口排除，不向后补移；不补采、不延长研究时间；区间能否形成待实际执行，当前不声称已有结果 |
| 数据限制 | 历史信息可得时间unknown；fetched_at不当作历史可得证据，仅用于事后研究。三股选定样本不代表全市场，不能据此宣称可交易或因果 |
| 固定资源 | 120秒、2GiB内存、256MiB产物、1线程、最多1次明确启动；0模型调用、禁止外发 |
| 当前状态 | ready_for_confirmation；approval_status=not_requested，approved=false、execution_started=false；questions/blockers为空，保留历史可得时间警告 |

## 来源与完整性核对

以下均与当前真实文件、能力登记及原成功回执核对，不重写旧来源或模型回答：

| 指纹 | 值 |
|---|---|
| 原快照及工作区副本SHA-256 | `97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31` |
| 当前完整source_hash，外发关闭 | `6b14a247eca4cda672fbe6b07fae7a7d8ffff93e0646640152ef6df6ea24747f` |
| 原analysis_source_hash，发送态外发true | `38ceaa6af37c379688b1d7baafbd494bc05ff1f4f256e1f8af7119d51bbfd18a` |
| capability_ref | `79d1cdc544e4aff222fd504a1a00c2e13ce7dac556c0669b66c507ac28597e36` |
| execution_code_ref | `cb20971e8af74307f70784af74012faf8acb580f658c11989f1b039203c47716` |
| 完整plan_hash | `87eb25e9e0a7acb34a55bc7580bbc9f9352ad9c9dd231d773a0534bb733a97e6` |

两个source_hash不同是本轮应保留的许可生命周期来源，不是忽略hash：原分析必须发送态true，当前只有外发位关闭，其余完整来源与能力精确一致；新计划绑定当前完整来源。编译器语义及compiler_plan_hash与原恢复回答的离线核对相同。代码、快照、数据能力、来源、轮次或预算后续变化，均需重新预览/审阅，不能拿当前hash确认另一份计划。

## 正式操作与验收

- 仅一次POST `/api/v2/research-lab/projects/{id}/plan-preview`，参数只含expected_epoch=1与当前proposal_id；浏览器守卫禁止其他所有写操作。确认checkbox保持未勾选，确认按钮禁用，没有启动按钮。
- 8703直连和5173代理GET返回相同完整计划、current=true、approval=null；页面桌面1440/手机390核对待人工确认及未勾选状态，无错误或溢出，截图已查看。
- 独立研究库只新增1份正式计划和课题的待确认状态；计划/批准/启动计数为**1/0/0**，原模型许可/回执仍3，旧成功/失败结果逐字不变；external_allowed仍false，可信能力来源登记未改。
- 36份保护源码/历史资产/路由hash、原快照及工作区副本、业务主库/WAL大小与纳秒写入时间均未变；没有打开业务主库连接或进行40GB全库checksum。研究metadata.sqlite发生的计划写入是本轮明确授权，不宣称整个研究库未写。
- 本次模型调用/token/费用、样本重算及研究执行均0。没有重复44项或真实模型质量验收。

证据：[plan.json](plan.json)为正式完整计划；[verification.json](verification.json)为状态、指纹与保护核对；[before.json](before.json)、[dispatch.json](dispatch.json)保留操作前状态及唯一预览授权标记；[preview-1440.png](preview-1440.png)、[preview-390.png](preview-390.png)为正式页面。

临时脚本位于项目根`_tmp/research-lab/preview-formal-u3-plan.py`，发现dispatch即拒绝重新提交。正式入口：`http://127.0.0.1:5173/?tool=research-lab`，选择“当前课题”，打开该课题的“研究计划与人工确认”。

## 等待用户审阅

本计划尚未人工确认，当前没有批准ID或计算许可。若用户要求改动参数，先保存新的用户定义并重新生成计划，不直接改JSON或替换hash。若用户明确批准确认，也只生成批准记录，不自动启动；启动仍需独立明确动作，本轮未授权，也未新增U3启动入口或U4真实worker验收。

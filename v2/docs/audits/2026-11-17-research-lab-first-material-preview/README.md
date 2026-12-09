# 首份真实受控材料与登记预览（待用户审阅）

日期：2026-11-17。用户授权复用三股快照，准备受控材料并生成预览；未授权登记确认、来源代确认、模型或研究计算。仅新增独立研究文件，不改旧快照/课题/数据库记录，不开放外发。

## 审阅摘要

| 项目 | 本轮结果 |
|---|---|
| 材料 | 既有三股2025日频快照，000001/600519/300750 |
| 日期范围 | 2025-01-02—2025-12-31，沿用既有243日日历，不重新认证交易所日历 |
| 文件 | 原字节副本143358字节，不转换/重采样/重抓取 |
| 原快照SHA-256 | 97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31 |
| 来源依据 | baseline-20261116/resolved.json/manifest.json及既有登记记录；本轮不重新核验供应商授权 |
| 成交量/复权 | 沿用lot（每手100股）及close_times_factor（收盘价×因子），不声称指定基准前/后复权 |
| 历史可得时间 | unknown；fetched_at不是历史available_at，只用于事后研究 |
| 程序质量 | 通过，729行/每股243行；重复键、无效键、非法日期、日历外记录、缺行、三项必需数值异常全0，字段和类型无缺漏 |
| 来源确认 | confirmed=false，待用户审阅，不代勾选新声明 |
| 准入 | needs_confirmation、can_confirm=false；仅缺source_semantics_not_confirmed，不是程序检查失败 |
| 登记/执行/外发 | 新版本未登记、未批准/启动研究，external=false |

preview_hash：`53defa4e4e471f898b19e0c9b3c64b4792627a09877cdc3a3130f7f13bbeb0ac`。材料编号、拟dataset_id及完整来源字段见material.json、preview-request.json、preview-response.json，不用抄写到其他合同再形成第二套字段。

## 操作与边界

1. C盘恢复约3.7GiB空闲；准备前保守要求至少1GiB，本轮实际只新增约数百KiB独立文件，不新增模型权重或大库。空间为时点记录，不保证后续持续可用。
2. 原快照hash与旧source、resolved.inputs、manifest.artifacts一致，resolved自身hash及证券/日历也一致。只读SQLite核对全部旧研究表/源码/主库元状态。未计算任何volume_ratio、return、事件、bootstrap或报告。
3. 按现行材料合同创建workspace/materials/{material_id}/data.parquet及material.json，两者均新路径且exclusive创建；不链接或覆盖原文件。
4. 显式调用一次正式POST /registration-preview，使用保存的请求，记录attempt=1/auto_retry=false。仅执行有限行质量检查并保存预览/owner绑定，不调用registration-confirm。未知历史时点如实保留；research_allowed声明沿用旧许可，但confirmed=false使新预览source的有效研究许可仍false，旧source许可不改。
5. 最终只新增四文件：材料字节副本、材料清单、registration_previews/{hash}.json、registration_requests/{hash}.json。verification.json逐项列路径；before/after核对所有旧文件hash和研究表行完全相同，主库/WAL大小/mtime不变（未连接业务主库）。正式仍3计划/3批准/2运行、原失败/成功/3模型回执保留，外发关闭。新dataset_id只存在于预览文件，没有写入flow_sources/facts。
6. 桌面1440/手机390共24业务GET均200、非GET拦截/页面错误0，材料列表可见、来源确认默认不勾选、材料表单未填不能生成新预览。保存预览显示“尚未登记/来源语义待确认”，诊断程序质量通过，来源单位/复权及unknown警告一致。未填来源或提交任何确认，截图和browser.json保存。旧隔离验收不重复运行。

## 下一步

请用户审阅上述来源、单位、复权、日历及事后研究限制。若同意，下一次可明确授权将来源confirmed改true并重新生成可登记预览；这会产生新preview_hash及拟dataset_id，不能沿用本次未确认指纹直接登记。新的预览仍需按精确hash人工审阅/确认登记，不自动批准研究或切换旧课题数据。存在来源疑问则先补依据，不猜测、不借由技术检查冒充来源认证。

查看：[正式实验室](http://127.0.0.1:5173/?tool=research-lab) → 数据能力 → 登记预览，选择“既有三股2025日频快照”。原登记目录仍只有旧三股1项，本轮未新增正式登记。

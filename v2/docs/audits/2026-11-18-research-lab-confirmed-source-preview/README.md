# 三股来源已确认的新预览：待最终登记审阅

日期：2026-11-18。按用户明确同意的来源、单位、复权、原日历及本地事后研究限制生成预览；未授权或提交最终登记、模型、研究计算。

## 审阅内容

| 项目 | 新预览 |
|---|---|
| 标的/范围 | 000001、600519、300750；2025-01-02—2025-12-31，原243日日历，每股243行，共729行 |
| 来源 | 既有三股2025日频冻结快照，沿用原resolved及既有来源合同；未重新核验上游代理/供应商授权 |
| 成交量/价格 | lot（手，每手100股）；close_times_factor（收盘价×当日实际复权因子），不冒称指定基准前/后复权 |
| 可得时间/用途 | unknown，仅本地个人事后描述/探索关联；不证明预测、因果或可交易性，不授予商业分发权 |
| 来源声明 | confirmed=true、research_allowed=true，来自用户明确审阅，不是程序认证 |
| 状态 | ready_for_registration、can_confirm=true、registered=false，pending_confirmations=[] |
| 外发与限制 | external_allowed=false；historical_availability_unknown_retrospective_only警告保留 |
| 必需技术检查 | 729行，重复键/日期异常/日历外/缺行/必需数值异常均0；不是指标或研究重算 |
| 方法结构准入 | 描述/关联均通过；候选数669/654仅按日历窗口核算，有效观测null，未计算；不代表批准或执行许可 |

## 身份与绑定

| 名称 | 精确值 |
|---|---|
| material_id | `material_782d42b97816985506c5924f8b23c19870999cc6b892106704acda429f37e1c5` |
| 快照SHA-256 | `97985bbdca284367095959cd096ca5d2a0f0b7fc97e051d139b628dd4cccce31` |
| 文件大小 | 143358字节，原字节不变 |
| 新拟dataset_id | `dataset_bc18031f523c06e539d8a845a54925407f0341d9084f602185b5e78dc5ed6d41` |
| preview_hash | `680b09d031b3581b99f19c1fec615eff5ebaede306193ef517202fc238f7a6d7` |
| request_hash | `0178579ab10a72da84dc80e037467babb8ac9b3928159f1dcf14f1319772d5b4` |
| source_hash | `926a0c3bba1f83894d18c56eb70be7364975b344a5f5f0ed0d41dd3290fa8d31` |
| facts_hash | `efba78720e39124b0a26a8e92ce887b8d04f415a2d5ad708ad3eccfa25e34d28` |
| 归属 | hexi，人工声明模式，无source_reuse |

相较原请求只将semantics.confirmed由false改为true，其他来源字段原样保留。新dataset/preview身份改变是完整声明纳入hash的预期结果，不是快照改变。已核对预览自hash、材料hash+完整spec产生的dataset_id、source/facts指纹，以及request_hash绑定的material_id/preview_hash/owner/完整spec。原未确认预览和请求不改写、不沿用其hash直接登记。

## 操作与保护

向8703提交1次`POST /api/v2/research-lab/registration-preview`，无自动重试，HTTP耗时约0.082秒（含有限行检查，不含前后核对）。随后2次GET读回8703/5173新预览，响应一致；不重复旧页面/模型/计算验收。

仅新增两份正式独立文件：
- `workspace/registration_previews/680b09d031b3581b99f19c1fec615eff5ebaede306193ef517202fc238f7a6d7.json`
- `workspace/registration_requests/0178579ab10a72da84dc80e037467babb8ac9b3928159f1dcf14f1319772d5b4.json`

before/after证明原36文件SHA256/大小不变，当前38文件；全部研究表行不变，仍3计划/3批准/2启动。业务主库/WAL大小/mtime不变，未连接主库，不以SHM元状态作证明。原实验、报告、失败、模型回执及快照引用不覆盖；外发关闭。无registration-confirm、批准/启动、模型/工作器/研究计算或生产代码修改；播放器及在用预览保留。

## 下一步须另行确认

用户审阅后，才可按上表精确material_id、preview_hash和request_hash提交最终登记。内容/指纹变化先暂停。登记也不自动切换旧课题数据、不批准或启动研究、不开放外发。

在[正式实验室](http://127.0.0.1:5173/?tool=research-lab)→数据能力→登记预览，可按hash区分新“可登记”版本与旧待确认版本。

证据：[请求](request.json)、[完整响应](response.json)、[核验](verification.json)、[读回](readback.json)、[本次授权](authorization.json)、[before](before.json)、[after](after.json)。

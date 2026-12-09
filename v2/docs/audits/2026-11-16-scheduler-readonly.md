# 调度状态读取与失效清理分离

日期：2026-11-16。状态：代码、隔离验收及重启后的正式接口/页面只读加载确认完成；真实待核实提示实例仍未实测。

## 当前契约

| 入口/情况 | 行为 |
|---|---|
| GET scheduler/status、runtime、runs、runs/{run_id} | 只读既有记录，不清理任务、不创建默认运行记录、不启动处理 |
| 数据库或调度表尚不存在 | 返回空记录/未初始化的禁用状态，不建库建表 |
| queued/running且进程及创建时间一致 | 返回alive，原状态不变 |
| 进程明确不存在或PID创建时间不同 | 返回dead及等待写操作清理提示，GET不改状态 |
| 归属缺失、非法、时间无效或进程访问权限不足 | 返回unknown及“执行归属待核实”，不推断失败，不解除活动任务保护 |
| 明确创建任务、整轮重试、质量修复写操作 | 清理已确认失效的queued/running记录；再执行原有创建/重试规则 |

读连接使用SQLite mode=ro与query_only；路径查询本身不创建目录，写连接才创建父目录。owner_observation、observation_notice为响应投影，不写回数据库，前端进度区域展示提示。

清理仅把失效调度记录标为failed并更新结束时间、失败说明和进度摘要，保留原任务范围与已有阶段结果；沿用状态和config_json条件更新，防止覆盖归属已变更的记录。它不执行新闻、不恢复单篇、不调用模型。未知归属可能继续阻止新任务，需要人工核实，不提供强制解除按钮。

不改变新闻处理、后台自动补答/传输重试规则、默认路由或调度开关。不新增兼容层或迁移。这里的只读保证针对上述四个调度状态接口；不将其他历史分析/质量接口的旧初始化行为宣称为已全部审计改造。

## 隔离验收

- 新增test_scheduler_readonly.py：14项，包括三个归属状态下GET前后全库逻辑快照一致、禁止调用初始化/修复/执行器、空库不创建文件、未知归属不清理且不允许重试、显式重试清理失效记录但不执行、非法归属、明确退出、只读连接拒绝DELETE。
- 受影响的既有进程归属及runtime测试5项；合计19 passed、76 deselected，16.48秒。所有数据库均为_tmp/scheduler-readonly-tests-1116d内临时库；runtime开关只操作隔离实例，未提交正式服务请求。
- 前端npx tsc --noEmit通过。新增状态提示的正式页面加载尚未确认，不重复既有导航/播放器验收。
- 首轮Windows沙箱测试停在asyncio socketpair创建；诊断后结束受阻进程，在获准的沙箱外执行同一隔离测试通过。不是业务超时，不据此修改生产逻辑。现有依赖弃用警告未扩大处理。

## 下一步与保护范围

上述正式加载确认已完成，不再作为待办。真实待核实提示、活动及重试执行继续待自然运行验收，不注入正式失败任务。没有模型调用、新闻重跑、Vault写入或正式任务状态清理，临时播放器继续保留。

## 正式只读确认（同日追加）

- 重启前直接用SQLite只读连接核对，无queued/running任务。确认原PID47564及uvicorn启动命令后停止，以相同参数启动PID23764，8703监听正常；未启用自动调度。
- status、runtime、runs、runs/{id}四个正式GET成功。runtime.enabled=false、active=false；41条调度任务、1条runtime记录，重启前和接口/页面读取后的完整两表逻辑摘要完全相同（SHA256：89ea29af7bbfd6cb5a0401cee7d3dbcb7daf5ea63e1f26950b6bd1b269ebf535）。这只证明核对的两表未变，不冒充全库审计。
- 5173正式管理页面实际发出scheduler/status只读请求；历史已完成任务可显示，服务器提供的新HistoryQualityPanel模块包含observation_notice展示。没有活动或待核实实例，未虚构此类状态，真实提示呈现明确未实测，沿用上一轮隔离契约验收。
- 浏览器禁止所有非GET及非本地请求，只放行health和本轮四类调度GET；其他管理后台读取主动拦截，因此截图内存在Failed to fetch提示，属于验收保护，不是调度接口失败。页面脚本错误0、写请求0；未提交创建、重试、修复。
- 验收脚本首轮误按数组读取runs.data，已按实际data.runs修正；属于测试脚本问题，未改业务代码或响应协议。
- 回执：项目_tmp/live-flow-lab/scheduler-readonly-formal-result.json；截图scheduler-readonly-formal.png；脚本verify-scheduler-readonly.py；后端日志_tmp/scheduler-readonly-backend.*.log。临时播放器文件原样保留。

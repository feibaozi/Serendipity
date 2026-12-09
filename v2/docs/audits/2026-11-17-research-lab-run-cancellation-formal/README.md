# 最小取消接口与页面正式只读联合确认

日期：2026-11-17。用户授权仅重启/GET确认，不制造任务、不提交启动/取消、模型、研究重算、预览或登记，外发关闭。

## 已确认

- 核实8703原uvicorn进程26252后，以原命令/工作目录重启为48544；5173前端7964保持不变，无调度操作。
- api.json保存3次GET：OpenAPI及8703/5173各一次runs。取消端点已加载且仅POST，严格要求attempt_id/fingerprint/confirm_cancel=true，额外字段禁止；只通过Schema核对，不调用该POST。
- 两端列表一致，仅原succeeded/failed两记录，对应成功46ed7168d80046f891e9ac74bdfd0483与失败bb4a332f2d8d44e6937f4452a2b13d97。均can_cancel=false、cancel_requested=false、attempt_binding/execution_status=null、activity=not_applicable；不补造历史活动绑定。
- 原批准因execution_changed失效，can_start=false/active_approval_id=null；未重新预览或批准，成功报告入口保留。
- Playwright Chromium（Browser插件不可用）桌面1440/手机390共28业务GET均200，页面错误/越界拦截/非GET均0。ResearchRun组件Vite源码映射hash匹配，无取消框或按钮、启动禁用；只读刷新不写状态，无横向溢出。未重复旧报告/模型/算法验收，截图及browser.json保存。

## 数据与未实测项

before/after确认正式baseline/assets/workspace全部文件hash、所有研究表行、当前代码及本轮主库/WAL/SHM元状态完全一致（未连接业务主库）。仍3计划/3批准/2运行，原失败/成功/报告/快照/3模型回执和待来源确认预览保留，外发false。仅新增脚本/日志/文档，无正式POST、模型或真实重算，原播放器与8737合成服务保留。

**没有真实活动任务，正式动态取消未实测。** 不制造任务补验，沿用上轮24项、受控合成子进程及固定回执页面证据。取消请求不等于已取消，更不是研究假设失败，最终状态以执行器回执为准。

## 收口与下一步

最小取消的必要施工、隔离验收及正式只读加载已收口；真实取消仅待未来明确授权的自然活动，不重复本轮验证。首材料来源确认/登记仍独立待授权。

下一业务方向可先盘点现有指标定义与产物引用，冻结最小指标资产/第二受控方法合同，不调用模型或重算，不先搭完整Agent平台。

[正式实验室](http://127.0.0.1:5173/?tool=research-lab) → 当前课题 → 研究运行，无需用户补做本轮只读验收。

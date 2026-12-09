# U2正式接口与页面只读联合确认（2026-11-16）

**结论：正式U2接口及页面新版本已加载，空目录保护正常。没有创建课题、登记许可、提交模型请求或研究计算。授权预览/双确认的正式运行态未触发，不能将源码加载确认称为真实授权验收。**

## 范围与服务

正式页面：`http://127.0.0.1:5173/?tool=research-lab → 当前课题`。浏览器插件不可用，使用已有Playwright Chromium；只读请求守卫仅允许实验室GET，其余业务请求全部阻断。没有注入模拟目录、课题、许可或回执，没有复用测试批准。

首次OpenAPI GET发现旧8703进程32612缺全部8项U2路由。在核对其ExecutablePath/完整CommandLine属于本项目后，按用户授权定向停止，沿原命令启动新进程59060：

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m uvicorn app.main:app --app-dir C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend --host 127.0.0.1 --port 8703
```

隐藏后台启动；5173继续复用PID7964，未重启前端、未修改代理和新闻路由。main没有本次自动调度/研究启动钩子。隔离预览8721/PID53280、8719和原新闻播放器未停止或删除。

## 验证内容

| 项目 | 实际证据/边界 |
|---|---|
| 后端接口版本 | 新OpenAPI的8项U2路径/方法全部存在；仅读取Schema，没有执行这些POST |
| 正式数据目录与课题 | 8703直连和5173代理共4次GET datasets/projects均200、`initialized=false, items=[]`，结果一致 |
| 前端对话/授权模块 | GET正式Vite的ResearchLab.tsx及ResearchDialogue.tsx，返回sourcemap原内容SHA-256与前次冻结源码一致；授权/预览/发送/撤销/未批准理解代码均存在 |
| 页面与空状态 | 1440×1000及390×844，“当前课题”、新建表单、空数据提示与空课题列表正常，无横向溢出；数据无选项、创建禁用；只点击视图/刷新，没有填写提交或点任何写操作 |
| 授权运行态 | 因正式目录/课题为空，未展示或提交真实preview/grant/understanding；只确认组件新源码已加载。双确认/撤销/异常等沿用上轮固定运输隔离验收，不重复 |
| 请求与控制台 | 重启后接口确认5次GET（含OpenAPI），浏览器业务请求24次均GET/200；额外2次前端模块GET成功。无POST、无被阻断的业务请求、最终页面异常/控制台错误0 |
| 研究与费用 | 模型调用/token/费用、研究计算、真实样本重算、正式数据写入均0；没有恢复历史批准或启动worker |

最初浏览器脚本把`**/api/**`设为守卫，误拦截Vite的`/src/api/`源码模块，导致页面标题未出现。仅修正验收脚本为`**/api/v2/**`后通过，应用代码没有修改；诊断保留在[initial-browser-diagnostic.json](initial-browser-diagnostic.json)。不把脚本错误记成产品回归。

## 保护范围与证据

确认前后34个文件完整hash相同，包含24份基线/原回执/持久资产，以及本轮受保护前后端源文件和新闻路由配置。约40GB业务主库及WAL大小、纳秒写入时间未变；没有打开业务SQLite连接，不将此称为全库checksum。正式`data/research_lab/workspace`始终不存在，GET未创建目录、建表或修复状态。

| 文件 | 内容 |
|---|---|
| [before.json](before.json)、[after.json](after.json) | 保护范围前后状态，完全一致 |
| [probe.json](probe.json) | 旧服务缺路由，只读探测 |
| [api.json](api.json) | 新OpenAPI、直连/代理目录响应及保护核对 |
| [browser.json](browser.json) | 模块来源hash、24次业务GET、空态/禁用状态及无错误记录 |
| [formal-u2-1440.png](formal-u2-1440.png)、[formal-u2-390.png](formal-u2-390.png) | 正式桌面/手机页面截图，均已实际查看 |

脚本在项目根`_tmp/research-lab/confirm-u2-formal.py`及`check-u2-formal-page.py`；日志为`u2-formal-backend.stdout.log/stderr.log`。不覆盖旧验收回执，不重跑后端55项、模型测试或真实样本。

## 当前状态与后续

U2最小接口/页面实现、固定运输隔离联验及正式只读加载确认均已完成。**未完成的是正式数据登记后的真实对话交接和渠道外发**；这不是页面加载失败，也不能通过只读验收冒充已完成。

后续如推进实际对话，先明确可信研究目录的登记范围和研究/外发许可，再限定真实模型验收；可以复用已有快照，不需要重算旧三股样本。该步骤会新增独立研究状态，不在本轮“正式数据不改”的权限范围内，本轮没有擅自实施。U3计划确认/明确启动页面、U4实际worker仍单独规划；模型提案不自动成为批准计划。

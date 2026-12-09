# 成功运行结果入口：正式只读联合确认完成

日期：2026-11-17。本轮仅获准重启V2及正式GET/页面核对，未重新计算、调用模型、预览、批准或启动，外发关闭，原失败保留。

## 服务与版本

核实8703/PID37840的uvicorn命令与监听归属后定向重启为PID30748，沿用原解释器、app-dir、工作目录、host/port；5173/PID7964继续复用。启动完成并确认新进程监听后才执行正式GET，不增加启动配置/业务逻辑或新闻路由改动。

[重启记录](restart.json)保存新PID、原命令及run_results源码hash；[前](before.json)/[后](after.json)的41份源码/资产/路由hash一致，与已隔离验收版本匹配。新结果/产物两个GET在正式OpenAPI中存在；2个页面模块sourcemap源码hash与现行ResearchRun/ResearchRunResult相同。

## 本次成功运行对应关系

| 字段 | 正式返回与冻结成功回执一致 |
|---|---|
| 课题ID | f278c91a20bd4af58edae78deaad8f2d |
| 批准ID | 86098dcc38ed494c9561fcd08c500d89 |
| plan_hash | 94366c795c0d57ab4c184bcafee39d3ac9875cdd7ee2f027a7b267beb59a6cd1 |
| 成功attempt_id | 46ed7168d80046f891e9ac74bdfd0483 |
| fingerprint | e404bf2d6e3549731e2765f1c3a7ff0a01a93cee03e1d1abb0b122e2767d0991 |
| 原失败attempt_id | bb4a332f2d8d44e6937f4452a2b13d97，完整保留 |

source_hash、analysis_source_hash、capability_ref、执行代码指纹/固定预算、输入及四产物SHA-256均与本次成功冻结记录逐项相同。不是读取旧historical_reference资产来代替本次运行。current plan因新增只读模块为execution_changed、旧批准is_current=false；**历史成功结果仍然可读，不要求重新批准或计算**。

## 只读验收结果

| 核对 | 结果 |
|---|---|
| 正式API及代理 | OpenAPI＋8703/5173各结果、report/bundle/result原字节、runs/plan/datasets，共15次GET成功 |
| 报告与JSON | report.html、bundle.json、result.json的HTTP字节hash与成功manifest一致；结果投影与原result/bundle完全相等 |
| 安全响应 | no-store/nosniff，报告sandbox CSP；快照/日志未请求，未开放任意文件 |
| 桌面与手机 | 1440×1100及390×844通过，34次业务请求全部GET/200，2模块源码匹配 |
| 页面内容 | 报告显示654有效观察及未发现稳定规律；结构化视图显示原result/bundle；来源视图显示本次批准/计划/attempt/fingerprint/来源/代码指纹 |
| 交互 | 打开、三视图切换、关闭与刷新正常，切换后iframe卸载；确认/启动禁用，原失败持续可见 |
| 错误/写请求 | 页面/控制台错误0、横向溢出0、被拦截写请求0，无预览/批准/start提交 |

详见[API原答/hash与响应头](api.json)、[浏览器回执](browser.json)、[桌面报告](report-1440.png)、[手机报告](report-390.png)、[桌面来源](source-1440.png)、[手机来源](source-390.png)。Browser插件不可用，使用已安装Playwright Chromium，没有重跑36项隔离或任何模型/样本验证。

## 保护范围与收口

正式workspace全部文件hash及所有研究记录前后完全一致（含成功与失败目录），41份保护文件hash及业务主库/WAL大小、纳秒修改时间不变。正式仍3计划/3批准/2启动（原失败1次＋成功1次），3份既有模型回执不变、外发false。未打开业务主库连接、未做全库checksum；无新模型、worker、研究计算或状态修复，新闻默认路由不改。

本轮新成功运行只读入口的实现、隔离验收与正式加载确认已收口。首个限定日频课题已具备理解→计划预览→人工确认→显式计算→报告/结构化/来源阅读的最小端到端路径；这不代表多方法、多Agent或实验室全部方案已完成，不因此增加自动执行权限。没有新的强制重算/重新批准任务，后续按实验室方案另定业务范围；原失败与隔离预览/新闻播放器继续保留。

正式入口：`http://127.0.0.1:5173/?tool=research-lab` → 当前课题 → 原成交量研究 → 成功记录的“查看本次报告”。

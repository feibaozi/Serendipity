# U3正式接口与页面只读联合确认（2026-11-17）

**结论：U3新接口和页面加载一致，现有理解完整、正式计划/批准为空。全程未提交plan-preview、plan-confirmations或start；没有模型调用、研究计算或正式研究状态写入。**

## 服务加载

首次仅GET读取OpenAPI，旧8703/PID59060缺U3三项路由。核对进程ExecutablePath、完整启动命令确属本项目后，按本轮用户授权定向重启为PID37432，保持原uvicorn命令、127.0.0.1:8703和工作目录。前端5173继续复用PID7964，不改代理、新闻路由或调度；隔离8731及原播放器保留。

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m uvicorn app.main:app --app-dir C:/Users/hexi/Desktop/VScode/Serendipity/v2/backend --host 127.0.0.1 --port 8703
```

新OpenAPI显示GET `projects/{project}/plan`、POST `/plan-preview`、POST `/plan-confirmations`全部加载。POST仅检查接口声明，没有实际执行。

## 直连、代理与页面

| 核对项 | 结果 |
|---|---|
| 正式接口 | 新OpenAPI及8703/5173两端datasets、已有课题详情、plan共7次GET成功 |
| 数据目录 | 同一已登记三股dataset、external_allowed=false，无变化 |
| 既有理解 | 课题`f278c91a20bd4af58edae78deaad8f2d`，epoch1、proposal_ready，当前理解与已成功恢复答复逐字段一致，补充未重复，三条模型回执完整 |
| 计划空态 | 两端GET plan均`plan=null, approval=null, current=false, reasons=[]`；课题plan=null，无隔离批准移入正式 |
| 页面入口 | 选当前课题后出现“研究计划与人工确认”和可用的“预览研究计划”按钮；只查看，不点击。未显示参数计划、确认按钮或“计划已确认”状态，符合尚无正式计划的空态 |
| 页面理解 | 三股/事后关联/收盘后、20日均量且不含当日、至少2倍、后5日复权收益正确；原失败回执仍显示待核实，不当作0消耗 |
| 新版本源码 | 正式Vite返回ResearchPlan/ResearchDialogue模块，sourcemap原内容SHA-256与U3冻结源码一致；额外2次模块GET，无修改 |
| 桌面/手机 | 1440×1100、390×844通过，无横向溢出、框架覆盖层或页面错误；截图已实际查看 |
| 浏览器请求 | 34次业务请求均实验室GET/200，非GET阻断守卫启用但没有越界请求；未提交预览、确认或启动，刷新只读 |

浏览器插件不可用，使用已有Playwright Chromium，无新依赖。未重复44项后端/隔离页面验收、旧模型理解或研究样本测试，只检查新版本正式加载与已有数据读回一致性。

## 无写入与保护

前后状态完全一致：36份受保护源码/测试/历史资产/路由文件hash、正式研究workspace全文件hash、业务主库/WAL大小及纳秒写入时间未变。没有打开业务主库连接，不把文件状态核对称为40GB全库checksum。

研究状态：1课题、2提案、3模型许可、3模型回执；**正式计划/批准/启动均0，external_allowed=false**。本轮未创建许可、恢复旧批准、补写轨迹或计算研究。正式服务重启本身未触发这些状态变化；GET没有初始化、生成或修复计划。

## 证据

- [before.json](before.json)、[after.json](after.json)：相同的完整保护状态与零计划/批准/启动。
- [probe.json](probe.json)、[api.json](api.json)：旧服务缺路由、新服务加载及直连/代理读回。
- [browser.json](browser.json)：34次业务GET、2个模块指纹、空态及无写入/错误记录。
- [formal-u3-1440.png](formal-u3-1440.png)、[formal-u3-390.png](formal-u3-390.png)：正式页面已有理解及计划空态。

脚本统一在项目根`_tmp/research-lab/confirm-u3-formal.py`及`check-u3-formal-page.py`；后台日志`u3-formal-backend.stdout.log/stderr.log`。正式服务当前PID37432；不停止原隔离预览或新闻播放器，不覆盖旧验收记录。

## 当前状态

U3计划预览/人工确认实现、隔离边界及正式只读加载确认已完成；**没有因此完成真实课题的正式预览/人工确认**。后续如获明确操作授权，可对当前课题生成未批准计划，再由用户审阅确认，不能通过GET或模型结论自动批准。U3启动入口和U4实际worker仍未接入/实测，不提前启动计算。

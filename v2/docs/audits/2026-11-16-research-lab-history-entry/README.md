# U0持久历史资产与U1只读页面验收（2026-11-16）

> 后续正式8703/5173只读联合确认已通过，见[正式确认回执](../2026-11-16-research-lab-history-formal/README.md)。下文“正式未启动/未验”保留隔离验收时历史状态；U2—U4仍未完成。

状态：**U0/U1限定范围已完成并隔离验收**。没有模型请求、研究计算、报告重建、旧批准迁移或正式业务数据库写入。只读页面不等于实验室已具备对话/计算前端。

## 1. 持久资产

- ID：`lab_asset_96a4ca825c648157fea885b4`。
- 路径：`data/research_lab/assets/lab_asset_96a4ca825c648157fea885b4`，不再依赖_tmp作为用户页面资产存储。
- 明确类型`historical_reference`，不是新运行、不是新批准的结果。
- 8份原字节复制文件：snapshot.parquet、result.json、samples.parquet、bundle.json、report.html、provenance/attempt.json、provenance/source-manifest.json、provenance/source-resolved.json；合计187171字节，另有新资产清单asset.json。
- manifest以所有文件hash生成内容ID；逐份复制前后核对SHA-256，原基线和维护报告未覆盖、未删除、未改内容。保留原source-manifest/源规范/报告attempt链，不把历史缺失的完整运行环境补填成当前环境。
- 显式`publish_history`才可建目录/复制，且同资产幂等；已有资产损坏时拒绝，不覆盖修复。发布先在项目根_tmp中暂存并完整校验，再原子移入持久目录，不暴露半成品。

发布记录与原文件hash见`publication.json`。该历史资产保存三股2025年研究和原no_stable_pattern/exploratory结论，不对应LAB.SYNTH夹具，不包含或恢复其旧批准。

## 2. 后端读取

`app/research_lab/assets.py`负责发布与纯读取；`app/api/research_lab.py`只注册以下GET，无发布/创建/确认/启动/修复HTTP操作：

|接口|内容|
|---|---|
|/api/v2/research-lab/assets|持久资产列表及轻量来源摘要。|
|/assets/{id}|已校验bundle、数据期间/标的/参数、来源hash。|
|/assets/{id}/artifacts/{name}|白名单原报告/原结果文件，不接受任意路径。|
|/projects|独立研究workspace中本地owner的课题摘要。|

root/研究SQLite不存在时返回明确未初始化、空列表，不mkdir、不建表。读课题使用mode=ro/query_only，不构造ResearchWorkspace/ResearchFlow，也不清理任务。hash/清单/来源链损坏返回409，不尝试重建或下载补齐。

历史HTML通过原字节返回，CSP sandbox/default-src none/限制样式与图片来源，前端iframe也设sandbox；JSON与文件响应不嗅探，不执行报告脚本。资产ID/文件名严格白名单，拒绝遍历及越界符号链接。

原本地操作守卫原样提取到`app/api/local_operator.py`，供新GET及原路由设置复用。loopback/Host/Origin/cross-site/forwarded限制不放宽；不是产品多用户认证。读取层不依赖业务主库连接。

## 3. 页面

永久入口`/?tool=research-lab`，沿用现有lazy工具页模式，独立ResearchLab页面。主导航增加“量化研究实验室”链接，没有改变既有回测、新闻工作流或默认路由。

- 历史结果：已发布资产列表、日期/股票、原结论、654有效股票日和现成等权差异；均直接读取原bundle，不重新计算。
- 原报告：原HTML及两张已有SVG，通过隔离iframe呈现，不重新生成图表。
- 来源链：资产ID、原报告回执、方法/期间、逐文件SHA-256和原研究限制。
- 当前课题：只读真实workspace；目前尚未初始化，显示“暂无研究课题”，不把_tmp隔离测试课题或旧失效批准放入。
- 刷新、视图切换和返回只改变前端选择/读取。没有创建课题、调用模型、确认或启动按钮；这些属于后续U2/U3。

## 4. 验收证据

|验收|结果|
|---|---|
|新资产/只读API测试|13项通过：逐字复制、来源链、幂等、缺目录无初始化、只读SQLite、损坏拒绝且不修、清单严格、路径白名单、跨站拒绝、GET无写入/无POST。|
|共享守卫定向回归|2项通过，原路由拒绝跨站和允许已批准设置的行为未变；配置/数据库/模型均由隔离夹具替换。|
|前端构建|tsc与Vite通过；已有大包体积提示仍在，未为此引入无关重构。新页面独立lazy加载。|
|桌面与手机|1440×1000、390×844通过；真实历史报告2张SVG非空，无横向溢出或覆盖；页面、来源链、课题空态、刷新及视图切换正常。|
|浏览器只读联合确认|17次API请求全为研究实验室GET且200；控制台/页面错误0。原来源和新资产hash未变，独立研究workspace未创建。|

Browser插件未提供，使用已有Playwright Chromium；没有安装新依赖。浏览器读取的是新API与构建页面，不是静态假JSON。截图`history-1440.png`、`history-390.png`、`provenance-1440.png`、`provenance-390.png`和`browser-check.json`已归档，代码/资产及证据hash见`freeze.json`。

先观察新模块缺失的预期红测试，后资产10项通过；HTTP测试受已安装TestClient接口差异及沙箱Windows事件循环socketpair限制阻塞。改用已安装httpx ASGI transport，在沙箱外运行本地隔离测试后13项全通过，未放宽正式守卫；挂起测试已结束。本轮自建临时测试目录已清理，不删除旧测试、真实资产或播放器。

## 5. 预览与尚未验收

隔离预览：`http://127.0.0.1:8719/?tool=research-lab`，进程PID 34668，脚本位于项目根_tmp/research-lab/lab-history-preview.py。该服务只挂载实验室GET和构建静态文件，没有加载正式业务应用/调度/执行入口，保留供查看。

正式8703后端及5173前端本轮未启动；正式服务新路由加载待正常启动后的只读确认，不宣称已完成正式联合验收。隔离预览的“返回平台”不是正式主平台服务替代。

U2真实对话授权薄接入、U3页面确认/启动与运行状态入口、U4实际worker派发仍未完成。本轮没有授予模型或计算权限，不重复81项或7次已有理解验收；下一步沿既定U2顺序先做受控薄接入及固定运输回执验证，不跳过许可/预算。

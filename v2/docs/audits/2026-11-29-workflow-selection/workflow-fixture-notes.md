# 正常入口夹具说明

新闻使用现有公开运行入口 app.news_policy.executors.run_with_models，内部真实 NewsWorkflow、run_daily_news、run_news_pipeline、事件解析、候选筛选与导航均执行。现有应用没有独立的 /news-policy/process HTTP 路由，因此未制造假路由，也没有调用系统调度。外部生成模型和 JEV 回答为固定合成 transport，运行入口和新增选择队列均未 mock。

研究使用现有 POST /text-research/ask 路由，由 TestClient 真正发送三个请求并保存成功结果。路由及 research.ask 未 mock，只替换 research.transport_for 为固定合成回答。HTTP 的 public 投影没有 personal_delivery 字段，排队事实通过持久候选和保存记录核验。

新闻第一轮和一次缓存回放共保留三候选，尚未筛选时投递入口为零。三研究保存后候选共六，第一次HTTP研究请求的缓存回放没有再调模型或增加候选。随后只在隔离数据库把研究所引的新闻改成新版，候选与研究保存的上下文均保留旧版，供后续真实筛选判断与补齐原文验证。

首个一体脚本在 TestClient 本地 socketpair 启动卡住，未写研究记录。已停止该自有进程，使用 resume_research_http.py 只续研究步骤。诊断显示 socket._fallback_socketpair 的 accept 被沙箱阻塞，require_escalated 后同一研究流程成功。没有重跑已完成新闻，也未向外部模型发请求。研究曾因夹具误用 object_kind 列名立即退出，改为实际 kind 列后续跑，未产生额外业务记录。

数据库路径重绑定在对象和业务入库之前，所有 get_conn 通过 app.db.connection 内的实际 get_v2_db_path 绑定本审计库。领域配置仅用项目临时目录中的两份合成配置。数据库 PRAGMA database_list 与根路径已记录在 workflow-fixture-receipt.json。

本工程子 Agent 不作最终新闻精选或核心资料更新判断。后续筛选 Agent 仅凭规则读取候选，维护 Agent 仅凭主库 README 和独立入口资料判断。五项受影响旧测试已适配“保存成功仅排队、通过判断后才投递”的新行为，并通过；收藏原文的正常入口测试保留。

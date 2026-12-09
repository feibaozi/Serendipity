# B1 新标准文本到知识变更集验收

审计日期：2026-10-27（Asia/Shanghai）。本批先同步11份维护文档，再接通最小受控出口。不是全量新闻处理、旧评分恢复或Obsidian内部迭代。

## 已完成

```mermaid
flowchart LR
  R[准入stdrel与首次冻结精读] --> V[核对原文/哈希/观察时点]
  V --> P[来源页+独立影响卡+对象索引+根索引日志]
  P --> C[既有知识变更集]
  C -->|人工采纳| W[既有写入与前像快照]
  C -->|拒绝| N[记录决定/不写知识页]
  W --> B[既有指纹保护回退]
```

- 新实现：`app/knowledge/standard_text_patch.py`。不调用模型，不复制旧evidence关系，不生成投资分或动态衰减分。
- 每新闻一个`01_Sources/News/news_id.md`，多对象共用；每关系一张`02_Knowledge/Objects/object_id/Evidence/stdrel.md`，保留A/B、各独立后果及方向、逐项引用、局限和版本。对象索引汇集卡片，根index进入影响卡，卡片进入来源页。
- 新POST：`/api/v2/evidence/standard-text-knowledge-patch-preview`、`-accept`、`-reject`。列表与`knowledge-patch-rollback`复用既有接口。前端stdrel明确分派，无失败转旧链。
- 现有变更集scope_type仍是relation/relation_batch；source_kind区分标准来源。未改表约束、未增加表或迁移，未改已有历史知识。
- 采纳需要confirm_write并重建同一预览，Vault根、原文/答案/页面哈希不符拒绝。已采纳重复请求幂等；回退保护人工修改。

## 验收与范围

|项目|结果|证据|
|---|---|---|
|后端七模块回归|57通过，含13项新桥梁测试|tests.xml|
|前端全部Node测试|55通过|源码测试及最终命令回执|
|TypeScript/Vite构建|通过；既有大chunk警告|最终构建回执|
|真实材料只读预览|5项、无冲突、无模型调用|real-preview.json / real-preview-report.json|
|真实Vault保护|62个文件逐个哈希相同，未登记/采纳正式变更集|formal_preview.py，DB连接强制只读|
|Chromium桌面/手机|1440×1000、390×844，无横向溢出或页面异常|browser-report.json / preview-*.png|
|页面采纳/回退接线|3次请求全部拦截模拟，不触碰真实库|browser_check.py / browser-report.json|
|真实采纳/拒绝/回退文件操作|在隔离DB+临时Vault完成，含幂等/篡改/过期/人工修改冲突|test_standard_knowledge_bridge.py / tests.xml|
|后端加载|hexi PID120632，3个新路由均可见，调度enabled/active=false|实际OpenAPI/runtime只读检查|

真实材料关系：`stdrel_046a8d2dafd9615b28192e6e`，恒烁股份存储晶圆产能协议的既有准入结果。选择该关系不代表本文新增模型判断，也不宣称当事公司已在图谱中完整覆盖。

## 发现与处理

1. 初版scope_type混入来源类型，触发6项SQLite CHECK失败。改用已有relation基数与stdrel/source_kind区分；没有为适配错误设计而修改Schema。
2. 多对象若各写不同来源内容会冲突。来源现在只含该新闻材料，关联解释单独成卡；隔离测试验证同新闻两对象共享一页。
3. 原稳定ID未绑定Vault根，可能跨库串用。新标准变更集身份包含解析后的绝对根；跨库对照及错关系重用均拒绝。
4. 健康检查原先只识别旧证据ID。读取有效新新闻与准入关系集，不创建旧表副本；新Source无需唯一relation_id。
5. 面板原统计字段与“新建Source”称呼不足。补齐计数，改为“新建页面”，保留同一面板和人工决定流程。
6. Playwright在沙箱内无法读取已装浏览器；经受控提权使用已有Chromium完成本地检查，未下载依赖。页面写入均拦截，真实内容与源预览只读。

## 复核入口

系统管理 → 证据与文本 → 知识维护 → 变更集 → 关系知识卡片。显式提供stdrel、Vault绝对路径和观察日期，生成预览后再决定是否采纳。真实Vault写入是用户后续精选决定，不是自动验收步骤。

后端复核命令（在v2/backend）：`python -m pytest tests/test_standard_knowledge_bridge.py tests/test_knowledge_patch.py tests/test_vault_lint.py tests/test_knowledge_summary.py tests/test_knowledge_writeback.py tests/test_knowledge_daily_update.py tests/test_standard_news_consumption.py -q`。前端（v2/frontend）：`node --test tests/*.test.cjs`、`npm run build`。独立复核应使用项目根_tmp中的basetemp，测试完清理。

本批临时测试DB和临时Vault清理，保留本目录回执/脚本/截图/代码文档指纹。研究综合新标准输入、共享宏观知识导出、Obsidian内部迭代未在本批推进；不据B1通过声称两个系统全部完成。行情财务、异常、原文、水位、真实Vault与调度保护不变。

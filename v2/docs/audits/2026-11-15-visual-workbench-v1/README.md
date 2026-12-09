# 可视化V0/V1定向验收

日期：2026-11-15。仅展示代码，无模型调用、新闻重跑、正式任务路由变更或Vault写入。

- 新增API：api/workbench.py；只读SQLite连接，复用发布快照与处理记录读取。
- 前端：VisualWorkbench、GraphCanvas；独立懒加载入口，避免挂载原业务页流程。
- `python -m pytest tests/test_visual_workbench.py -q`：3 passed。同名ID隔离、字段裁剪、历史映射严格匹配、拒绝写入。
- `npm run build`：通过；Three.js分块大小警告仍在。
- Playwright：见browser-results.json、desktop.png、article-detail.png、mobile.png、mobile-graph.png。画布非空、拖动改变像素、两域切换、真实关联详情、研究URL、手机关闭面板通过。无pageerror、无非GET请求。
- 读取现有数据：90标准对象/196有向边/57绑定，发布revision=3；427条处理记录分页读取，未运行这些文章。
- 新闻样本：e1e532ec4b530d25de00d9bd0788ccf981cb6974e16015decdc39bad34f8a847。冻结图与发布图及画像hash完全匹配。
- 未验收：长期FPS/显存释放、全屏、正式8703新接口加载、原研究页业务链；V2产业链层级和二维、V3/V4工作流未实现。

使用：重启已有V2后端，打开http://127.0.0.1:5173/?tool=visual-workbench；选择已保存新闻，搜索对象并查看详情。正式服务不自动重启，临时验收服务停止，不需人工再跑模型。

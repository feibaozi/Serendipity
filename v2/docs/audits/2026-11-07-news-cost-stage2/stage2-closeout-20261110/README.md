# 新闻成本第二阶段：选定改动收口审计

审计日期：2026-11-10（Asia/Shanghai）。结论：本轮已选定的功能接入与有限验收完成；整日人民币费用/长期分布尚未对账，不冒充全链同比降幅。本次只修改文档、运行只读HTTP检查，无新模型请求或新闻处理。

## 1. 当前采用矩阵

| 项目 | 最终取舍 | 实际状态 |
|---|---|---|
| 新闻事件解析 | v4 Prompt/原events+unknowns Schema，仅source启用enabled+low | 真实单篇已返回并落库，首次成功冻结不变 |
| 语义筛选 | 暂用官方DeepSeek disabled；保留JEV独立显式路径 | .env选择deepseek，模型/Prompt契约隔离，无自动互换 |
| 打包 | DeepSeek同ready阶段kind→对象→事件稳定相邻排序，原共享表及预算 | 单篇入口8→5请求，实际输入116,686→70,320，少39.74%；不外推整日 |
| 内容分类/自动跳过 | 不采用 | 不加content_form，不新增分类请求，不授权提前删除 |
| 资格模式/目录删减 | 不采用 | 保留原强度/完整目录，不再重复铜边界案例 |
| 导航/共享解释low | 不采用 | 保留原强度和轻导航职责，不恢复长篇逐对象精读 |
| 稳定前缀/解析资格合并 | 后续候选，暂不施工 | 没有把收益未明的复杂设计当本轮完成前置 |

候选仍可借整篇新闻形成合理联系，利润不确定、融资压力等局部表述不能单独生成新增影响。include不是方向/评分；新闻—对象首次导航及受控消费不因局部事件数量重复累加。Obsidian内部迭代、云端/可视化/研究实验室不属于本次工作。

## 2. 已有验收证据，不重复外发

- [源解析最小采用及86项回归](../source-low-adoption-20261109/README.md)。
- [正式单篇真实交接](../source-low-live-acceptance-20261109/README.md)：12请求144,239token，58筛选任务/5对象，3related/2unknown；同范围0模型调用恢复、原9行调用不变。
- [新装包小范围对照](../screening-regroup-validation-20261109/README.md)：5个新请求70,645token、56任务、对象集合不变；4事件级差异按已确认口径保留记录。37项回归及旧任务零调用重复通过。未把新实验判断覆盖正式结果。
- [候选替代探索与接入计划](../../../JEV筛选模型替代计划.md)：R0—R6当前状态已更新，不再写未施工。

这些数值不是本次新增请求，也不合并成整日运行成本。模型响应、失败、未通过的候选、一次误重复请求记录继续保存，不清除历史反证。

## 3. 启动器、配置与代码核对

实际读取`dev-launcher/config/projects.yaml`的`Serendipity-V2 / backend`配置：

```text
解释器 C:\veighna_studio\python.exe
参数   -m uvicorn app.main:app --host 127.0.0.1 --port 8703
cwd    C:\Users\hexi\Desktop\VScode\Serendipity\v2\backend
健康   http://127.0.0.1:8703/api/v2/health
```

启动器继承父进程环境，backend自己按项目根定位.env；检查进程无NEWS_SCREENING_PROVIDER环境覆盖，实际读取为deepseek。项目根和cwd一致，没有指到旧副本；导入source版本v4/schema v1、字段仅events/unknowns，DeepSeekScreening._groups为当前实现。检测到DeepSeek两配置Key、Typesafe四Key，不记录值、不重新探测账户余额。

通用生成配置仍thinking enabled、max_output393216。source低推理是调用时task-local策略，而非全局配置改low；筛选独立客户端为disabled。此静态/启动环境检查与前次实际source_low回执、模型参数mock测试共同构成证据，不能说本次HTTP请求再次触发了low。

**启动时请选启动器里的Serendipity V2项目。** 根`start_serendipity.cmd`是旧dual入口，本轮没有修改或删除旧启动入口；不能以旧入口运行成功替代V2配置验收。

## 4. HTTP实际检查

起始8703/5173均未发现监听。审计脚本在同解释器、同参数、同cwd及继承环境下启动独立临时uvicorn，不改正式代码或新增诊断接口；未操作启动器GUI，不冒充已由GUI启动。只访问原有只读GET：

| 接口 | HTTP | 结果 |
|---|---:|---|
| /api/v2/health | 200 | ok=true，V2服务 |
| /api/v2/news-policy/processing-records?limit=5 | 200 | 原记录列表可读 |
| /api/v2/news-policy/processing-records/b6ea945df75c3960e959ad670e13577643f39e7459636aca39880adb6d6da035 | 200 | complete，5对象、消费complete，writes_performed=false |

读回江波龙/佰维存储/内存模组related、存储控制器/中科曙光unknown，与冻结原答一致。未请求ask/accept/archive/process等POST，没有采集、模型调用、调度或Vault写入，也没有重跑任何新闻。

临时服务由审计脚本finally终止并等待退出；没有终止用户已有服务。核验后不留下常驻进程，不承诺前端视觉验收或GUI进程继承环境与本次环境永远一致。若将来父进程设置同名环境变量，它会覆盖.env，届时须重新核实。

## 5. 文档同步范围

同步当前采用值与最新状态：成本收敛专项、JEV替代计划、全局图谱当前总表、升级方案、升级进度、一体化方案、V2数据层、plan-index、文档中心README。只更新当前入口/状态，不重写第一阶段正文、历史原答或测试过程记录。

重点消除顶部“尚未修改生产”“R2—R6未施工”“HTTP未验证”等已过时表述；旧日期检查点仍作为过程材料保留，并明确不覆盖最新结论。成本专项采用矩阵负责当前阶段取舍，全局总表负责总体进度，JEV文档负责提供者路径记录，不建立新线上控制面。

## 6. 后续怎么做

1. 本轮选定功能可以收口，不需继续全图/同输入付费复验，不增加观察期、灰度控制或审计按钮。
2. 正常使用启动器Serendipity V2。正常新增/未成功任务按当前路径执行，成功阶段继续复用；不把当前所有历史新闻都重新纳入。
3. 利用既有source history、screening call execution、navigation attempts和真实账单记录按阶段归集输入/输出/缓存/失败。不要为“统计”再调用一次模型，不新增复杂计费系统。
4. 整日样本够用时再核对整体消耗及账单，包含失败与渠道，不简单叠加不同范围的32.7%、39.74%等降幅。当前没有给出新的固定金额或整日承诺。
5. 暂缓项继续暂缓。除重大业务偏差外，不为少数边界不停改Prompt、重做画像或换模型。

## 7. 证据文件

`preflight.json`：脱敏配置与导入版本；`http-verification.json`：接口/进程退出断言；`http-1.json`—`http-3.json`：原HTTP返回；`backend.log`：本次启动/请求日志（Windows terminate不保证输出优雅退出日志，停止以进程退出断言和端口核查为准）；`audit_runtime.py`：复现代码。脚本拒绝覆盖已有8703用户服务，若启动失败仍在finally记录并停止自己创建的进程。无Key值、无完整环境转储。

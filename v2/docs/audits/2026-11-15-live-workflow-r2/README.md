# R2剩余接线隔离验收（2026-11-15）

## 范围与结果

- 方舟原信号量、通用KeySlot及原AccountPool：等待、获取、速率等待、释放；原容量与调度不变。
- 筛选包：call_ref、operations、task_count穿过线程上下文，关联原文章、账户和请求槽。
- requests/SDK实际调用入口：开始、返回、异常；不是服务端收件或SDK内部重试计数。
- 有界旁路观测：写入失败与丢弃累计数、页面降级提示；观测异常不改变业务返回。

## 定向验收

后端命令（在v2/backend执行）：

```text
C:/veighna_studio/python.exe -m pytest tests/test_observation_boundaries.py tests/test_live_snapshot.py tests/test_news_account_pool.py tests/test_news_workflow.py tests/test_news_screening_executor.py tests/test_news_model_transport.py tests/test_domain_ark_transport.py tests/test_deepseek_screening.py -q
```

结果：81 passed，16.57秒。覆盖假传输异常释放、上下文传播、旁路异常隔离、容量丢弃，以及受影响原工作池/筛选执行器/传输回归。测试发现并修正packet局部变量遮蔽、共享模块导入路径问题。

前端npm run build通过；原有大chunk警告仍在，未为本任务改打包架构。

浏览器脚本：项目根目录`_tmp/live-r1/check-r2.py`，截图`_tmp/live-r1/r2.png`。使用临时SQLite和实际只读handler；拦截其他API，验证工作位2、等待速率、HTTP/SDK请求、横向包、观测降级。无页面脚本错误，无正式业务库创建。仅本次新增展示的桌面验收，不重复旧图谱性能验证。

## 未实测与边界

- 未运行新闻、调用任何模型、修改默认路由或正式业务数据，未重启正式服务。
- 未验证真实任务占用、服务端收件及SDK内部重试；不得据此宣称真实全流水线验收完成。
- 写盘持续失败时，读端只会看到旧快照；失败累计数须在后续成功写入后可见。
- 当前仍是最小三栏观察页；采集/完整路线收尾属于R3，完整动态管线属于R4，正式只读确认属于R5。

# 失败观察摘录

以下是2026-11-17本轮工具输出的摘录和归因，**不是原始文件字节副本**。pytest后续以同一basetemp重建了合成目录，原临时attempt文件不再作为可验hash的原始资产；不将其重建/补签为所谓原回执。正式研究目录的历史失败记录保持原样。

## Windows原子状态替换竞争

- 用例：test_synthetic_running_process_is_cancelled_without_analysis。
- 当时合成attempt ID：61d5d09c56fc4c92847bcd6cc1fbe8e0。
- 工具回显：status=failed、elapsed_seconds=0.041、peak_rss_bytes=0；worker_pid=43588。
- 错误摘要：`PermissionError: [WinError 5] 拒绝访问`，`attempt.json.tmp-661bae86852a4854b8f013367f62b57b`原子替换`attempt.json`时失败。
- 共享删除句柄的后续定向试验仍出现同类错误，未把该试验当有效修复；该实验代码已移除。
- 最终改为同一服务进程的读写互斥，原子发布及取消规则不变。受控并发测试和原运行取消用例通过，见最终JUnit；没有自动重跑失败业务任务。

## 过时的测试替身

`test_late_cancel_does_not_relabel_winning_success`的替身没有接受M3新增的method关键字，导致测试未进入发布回调。修正替身签名，未更改业务终态赢取规则。后续测试通过，不宣称此签名问题是正式业务数据错误。

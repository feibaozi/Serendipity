# 指标与描述方法正式只读联合确认

日期：2026-11-18。结论：正式加载确认通过；不代表真实描述研究已执行或整个实验室完工。

- 后端PID 48544→38376，仍为127.0.0.1:8703；前端7964/5173沿用。重启前无dispatching研究任务。
- [API证据](api.json)：19次GET，直连与代理一致，三指标/两方法及描述21日准入、计划入口已加载；旧批准失效、启动不可用。
- [页面证据](browser.json)：1440/390桌面手机42次研究GET，5模块源码hash匹配；数据目录、原计划失效提示、原报告/结构化结果/来源链一致，无页面错误、写请求或横向溢出。Browser plugin not available，使用Playwright Chromium。
- 原成功attempt `46ed7168d80046f891e9ac74bdfd0483`：654观察，结论no_stable_pattern；报告字节hash与结果清单一致，CSP sandbox/no-store。原失败 `bb4a332f2d8d44e6937f4452a2b13d97` 仍可见。
- [before](before.json)/[after](after.json)完全一致：36研究文件SHA256/大小、全部研究表行、24研究模块hash、业务主库/WAL大小与mtime；不全量hash约40GB业务库，未以SHM元状态作无写证明。计划/批准/启动仍3/3/2，外发false。
- 无POST、模型调用、工作器调用、真实重算、重新批准或登记。原三股登记缺保存诊断如实显示，来源仍待确认。
- 未实测：正式描述课题预览/批准/执行、真实模型描述理解质量、真实活动取消/派发。没有为验收制造任务或数据。临时播放器保留。

`catalogue-*`、`plan-*`、`report-*`、`source-*` PNG分别记录两种宽度截图。脚本已归档；运行中的后端stdout/stderr仍留在`_tmp/research-lab/metrics-formal.*.log`，本轮不删除活动日志。

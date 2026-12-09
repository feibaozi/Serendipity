# 曲线布局与观测事件前端接入验收

日期：2026-11-16。范围：可视化方案正式接入②③，非后台重试或业务功能调整。

## 实现

- `PipelineLanes` 使用紧凑等待节点、曲线槽位束和账户分组。固定线路仅来自静态目录，空闲保留，未知容量不猜测。
- `liveTransitions` 负责连续事件去重与基线；`PipelineTransitions` 负责辅助线路和动画；`LiveWorkflow` 负责轮询、暂停、断线和异常清单。
- 补答与渠道回退共享同阶段唯一逆向路线，保留不同事件名称。暂挂、恢复中、明确解除分别显示；分支失败不扩大成整篇失败。
- 只在唯一已知失败尝试/槽位绑定下播放处理线后半程，否则从已知等待端点开始。未知环节只列记录。
- 首次打开、恢复观察、重新可见、断线重连、切批、序号缺口不回放历史。同任务新状态覆盖旧动画；其他分支独立。
- 4秒是显示动画时长，不是模型完成率。128项视觉队列是有界展示，不影响快照中的异常清单。

## 定向验证

| 检查 | 结果 |
|---|---|
| `live-transitions.test.cjs` 与 `live-fixed-topology.test.cjs` | 14项通过 |
| TypeScript构建检查 | 通过 |
| Vite生产构建 | 通过；已有大chunk提示仍存在，不在本轮优化范围 |
| 正式组件隔离浏览器 | 211条固定线、14条辅助线几何稳定；桌面与390px手机通过 |
| 转移语义 | 补答、回退、已知失败后半程、暂挂、恢复中、解除通过 |
| 生命周期 | 暂停/隐藏/断线/切批不补播，卸载停止轮询通过 |
| 业务副作用 | 真实业务请求0，模型调用0，新闻执行0 |

浏览器使用Python Playwright，当前没有可用的浏览器插件测试入口；仅访问本地隔离入口，所有业务接口由测试拦截器提供明确模拟状态，其他请求拒绝。证据位于项目 `_tmp/live-flow-lab/`：`verify-formal-transitions.py`、`formal-transition-result.json`、`formal-transition-retry.png`、`formal-transition-held.png`、`formal-transition-mobile.png`。

本轮发现并修复手机section内边距造成的页面溢出。原临时播放器和320篇场景保留，未修改正式默认路由、后台重试规则、容量、数据库或Vault。

## 正式服务只读联合确认（2026-11-16追加）

后端原进程46056启动于11月15日09:24，早于观测代码更新。经核对原启动器命令，在接口idle时重启为47564，继续使用原Python、工作目录和8703端口，无启动参数或业务配置修改；启动日志确认服务完成加载。前端5173及临时播放器5184保持原进程。

`verify-service-readonly.py`访问正式5173页面及8703接口，没有注入模拟状态：

- 直连与前端代理live响应相等，HTTP200、`writes_performed=false`。
- 静态契约为news_live_topology_v1；11等待节点、211曲线业务线、14常驻辅助线。两个唯一资源池DeepSeek32、方舟8与页面相符，不按阶段累加。
- 三个新版前端模块实际由Vite提供，曲线布局与明确恢复事件消费者已加载。桌面、390px手机无页面异常；辅助线无错误高亮，转移光点0。
- 响应idle、articles为空。读取代码规定idle不带transitions；页面正确显示暂无运行和转移记录尚未提供，没有伪造空批次或历史事件。因此不能把本次确认写成真实补答/回退/恢复事件已验收。
- 浏览器只放行本机GET和workbench读取接口，实际没有被阻止的业务写入尝试，没有模型调用、新闻执行、默认路由或重试规则变更。

证据仍在临时目录：`service-readonly-result.json`、`service-readonly-desktop.png`、`service-readonly-exceptions.png`、`service-readonly-mobile.png`、`service-confirm.*.log`。播放器首页HTTP200，继续保留。

## 尚未实测

真实活动下的实时补答、回退和恢复仍未实测，等待自然业务发生，不启动任务制造轨迹。隔离 `formal.html` 为测试拦截器专用入口，不是业务接口模拟服务；用户模拟查看仍使用现有播放器首页，正式只读页面为5173的 `?tool=visual-workbench&graph_view=live`。

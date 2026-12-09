# U2最小对话、外发与费用授权页面（2026-11-16）

后续状态：正式接口/页面只读加载已于2026-11-16确认，见[正式记录](../2026-11-16-research-lab-u2-formal/README.md)。正式目录为空，授权运行态/真实外发仍未触发；下方“正式加载未验/下一步确认”为本次隔离验收时的历史状态，原回执/hash不覆盖。

状态：**页面及U2既有HTTP合同已固定运输隔离联验；正式服务加载、正式数据目录登记及真实渠道外发未验。** 本轮不进行U3计划批准/启动或U4计算派发，不把页面验收当作真实模型或研究运行成功。

## 实现范围

入口沿用实验室`?tool=research-lab → 当前课题`。历史结果保持只读，徽标只在历史页写“历史只读”；课题页为“理解与澄清”。没有新增后端接口、存储表、模型Prompt/Schema、渠道或依赖。

| 页面动作 | 复用U2合同 | 边界 |
|---|---|---|
| 打开课题页、刷新、选择课题 | GET datasets / projects / projects/{id} | 只读，不初始化、不修复、不授权、不外发 |
| 新建课题 | POST projects | 只选择可信工具已登记数据；填写原始想法。空数据/空想法不能提交 |
| 保存补充 | POST projects/{id}/answers | 用户指定六类业务目标之一或多个；只保存用户反馈，不自动调用模型 |
| 外发预览 | POST understanding-preview | 显示真实用户材料、渠道、思考模式、输出预算、保守token/费用预留、许可有效期及四类hash；未保存补充时不能预览 |
| 登记授权 | POST understanding-grants | 外发、费用两个独立checkbox，默认不选；缺一不能授权。未知价格/不可授权不能提交；授权成功仍不发送 |
| 显式发送 | POST understanding | 使用服务端grant和浏览器生成的单次request_key，按钮/同步锁防连击；不接受用户输入模型答案或权限 |
| 撤销授权 | POST understanding-grants/{id}/revoke | 不修改后台重试规则；本页持有未消费授权时禁止切换课题及补充，撤销后才能更改 |
| 理解与请求回执 | GET projects/{id} | 显示模型理解、用户原话依据、建议/未明确栏目及待澄清问题。**理解始终是未批准提案**；显示最近100条回执，用量未知不记0，配置费用非账单 |

保存补充后旧理解显示“历史理解 · 非当前轮次”，不因旧答案可读而批准新计划。没有prepare/confirm/start按钮或请求。刷新不会重放旧请求；网络结果不明时本地发送按钮锁住，不自动换key或补答，可只读刷新及显式撤销。后端仍负责最终幂等、过期及版本复核。

刷新/切页或关闭浏览器不意味着取消已经发出的HTTP请求；不能宣称停止了渠道执行。浏览器不会跨刷新自动恢复/续发许可，未消费许可由既有撤销/TTL规则处理，不新增自动修复或重试机制。

## 隔离环境

- 构建：`v2/frontend`执行`npm run build`，TypeScript及Vite通过，无新依赖；保留已有全站大chunk警告，未做无关拆包。
- 页面：`http://127.0.0.1:8721/?tool=research-lab`，顶部明确标注“隔离验收 · 合成数据与固定运输回执 · 不调用模型”。当前仅用于开发验证，不是正式8703。
- 后端：独立FastAPI仅挂现有研究router，不导入正式app/main，不启动日闭环/调度。研究库为项目根`_tmp/research-lab/u2-dialogue-ui/workspace`，X合成股票和已有v2理解夹具，不复制真实样本。
- 运输：仅PROTOCOL.send替身，保留before_send许可复核；SDK真实渠道设为拒绝。返回的50输入/80输出token、model=fixed-transport-only均为测试值，不是实耗或账单。
- 浏览器：Browser plugin不可用，使用已安装Playwright Chromium；1440×1000及390×844。没有修改正式8703或5173的代理/渠道；本轮不做正式服务加载确认。

临时服务器/验收脚本都在`_tmp/research-lab`，不进入正式应用。验收完成后开发预览8721暂留供查看；正式页面确认后可定向停止PID53280，并在不影响旧新闻播放器的情况下清理本次专用临时目录/脚本。证据已复制到本审计目录，删除临时区不丢验收记录。

## 验收结果

主流程：[browser-check.json](browser-check.json)。新建课题→准确预览→缺一项同意阻断→双确认授权但无运输→撤销→重新授权→显式发送固定回执→显示未批准理解→保存补充使旧理解失效→只读刷新。共27个研究业务HTTP请求，无页面异常/控制台错误；创建与发送各连击一次仍各只有一次对应POST。

定向边界：[boundary-check.json](boundary-check.json)，7组新增边界全部通过：

1. 展开的外发payload保留原话，不含观测数据行或snapshot路径。
2. 注入网络中断：不重发，发送按钮保持禁用，可撤销；此项没有到达运输层。
3. 固定非JSON：显示回答未通过校验及持久回执，不产生提案、不自动补答。
4. 固定运输失败：显示结果待核实及未知用量，不自动重试。
5. 预览后另一个客户端补充：授权409，刷新使旧预览失效，重新预览必须重新勾选同意。
6. 仅UI响应夹具标未知价格/不可授权：授权按钮禁用，不提交grant；后端未知价格准入已在U2验收，本轮不重复。
7. 刷新仅GET，读取前后隔离metadata.sqlite字节hash完全一致。

边界注入产生预期控制台`net::ERR_FAILED`与HTTP409各一次，已单独归档；非注入错误0，无框架覆盖层。桌面及手机截图已实际查看，没有横向溢出/遮挡。7组边界及主流程合计固定运输3次（1成功、1格式失败、1运输失败），**实际模型调用/token/费用/真实样本计算均0**。最终隔离库2课题、1提案、5许可、3回执；`flow_v2_plans / approvals / starts`全为0。

没有重跑既有55项后端许可/协调层验收或模型质量测试，只验证新增前端边界。后端代码和新闻路由hash与U2冻结一致；24份历史来源/资产hash、主库/WAL大小与纳秒写入时间不变；正式研究workspace仍不存在。完整保护检查与新源码/截图hash见[verification.json](verification.json)。不把文件状态核对称作40GB全库checksum。

## 复现与后续

| 内容 | 文件 |
|---|---|
| 隔离启动 | `_tmp/research-lab/u2-dialogue-preview.py`，仅127.0.0.1:8721 |
| 主流程脚本 | `_tmp/research-lab/check-u2-dialogue-ui.py` |
| 失败/失效边界脚本 | `_tmp/research-lab/check-u2-dialogue-boundaries.py` |
| 源码/资产归档脚本 | `_tmp/research-lab/archive-u2-dialogue-ui.py` |
| 页面源码 | `v2/frontend/src/pages/ResearchDialogue.tsx`及`ResearchLab.tsx` |
| API及样式 | `v2/frontend/src/api/researchLab.ts`及`pages/researchLab.css` |

以上Python脚本使用`C:/veighna_studio/python.exe -B -X utf8`运行，Windows浏览器/套接字在沙箱外执行。成功的真实模型回执未重问，无研究计算。

下一步仅做正式服务加载后的GET/页面只读联合确认，核对空数据目录和可用入口，不提交真实新建、授权或模型请求。若需真实对话，再单独明确可信研究数据登记及实际外发范围。U3人工计划确认/明确启动、U4worker仍未接页面；不能把U2授权当作这些权限。

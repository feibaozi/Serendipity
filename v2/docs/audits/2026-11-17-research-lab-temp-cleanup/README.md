# 实验室临时副本定向清理

日期：2026-11-17。按用户授权核对归档、解除测试对临时回执的依赖，再删除纯pytest副本及停用日志。不运行模型、研究计算或正式写操作，不停止预览/播放器，不改默认路由或外发许可。

## 测试依赖调整

`test_research_lab_history_assets.py`原REPORT直接指向`_tmp/research-lab/l1a-closeout/receipt-fe3ddc1d2da29319058b`。现改从已有持久资产`data/research_lab/assets/lab_asset_96a4ca825c648157fea885b4`读取：先read_asset验证完整来源链，再把原报告/JSON/samples及三份provenance文件逐字节复制到pytest夹具中恢复发布输入布局，按原asset.json验证SHA-256。不改原回执directory、不改答案、不生成报告，不计算收益/指标。

清理前持久资产7份对应文件与原临时回执hash一致，完整asset各文件hash通过。仅改测试夹具，无业务代码、执行器、批准或模型合同变更。历史报告发布/篡改拒绝/只读接口等13项在清理前后均通过（8.83秒/9.67秒，见两个XML）。既有python_multipart弃用警告保留；后次禁用cacheprovider引发既有cache_dir配置提示，不是业务失败。测试代码不再依赖_tmp报告，旧临时原回执本轮仍保留，不因解除依赖而顺手删除原始研究材料。

## 删除范围

plan.json逐项记录删除前每个文件的相对路径、大小、SHA-256、对应归档证据及活动进程；after.json记录删除核对。没有备份全部测试数据库副本；既有验收文档和证据保留。14份小体积停用服务日志先存本目录retired-logs并核验hash，再移除临时区原文件。

| 合成pytest目录 | 已有验收依据（audits内） |
|---|---|
| u3-final、u3-green、u3-more-red | 2026-11-17-research-lab-u3-plan |
| u2-final、u2-green、u2-reader-final | 2026-11-16-research-lab-dialogue-u2 |
| start-verified、start-final、start-green | 2026-11-17-research-lab-u3-start |
| handoff-final、handoff-check | 2026-11-16-research-lab-v2-handoff |
| intent-contract-final、intent-contract-check | 2026-11-16-research-lab-intent-contract |
| question-closure-regression | 2026-11-16-research-lab-question-closure |
| flow-final、flow-green、flow-packet-final | 2026-11-16-research-lab-flow.md |
| v2-adapter-green、v2-adapter-edges | 2026-11-16-research-lab-v2-channel |
| model-access-final、model-access-green | 2026-11-16-research-lab-model-access.md |
| execution-final、execution-green | 2026-11-16-research-lab-l1a-closeout.md |

共23目录＋14停用日志，942文件、52,513,175字节（50.08 MiB，按不重复跟随pytest链接统计）。历史文档中的basetemp路径属于当时可再生成的测试输出，不再承诺目录仍存在；归档结果不删除/重写。保留脚本中的旧合成输出路径是历史复现用途，不是正式运行依赖。

日志仅清理以下7组stdout/stderr：formal-backend-current、formal-backend、live-result-formal-backend、u2-formal-backend、u3-formal-backend、u3-start-formal-backend、worker-cwd-formal-backend。根据stderr中的启动PID确认进程均已退出，删除前独占打开确认不在使用。

## 安全及保留范围

所有递归删除先验证绝对路径是项目_tmp/research-lab的直属指定目录，根不能是链接；pytest的current符号链接仅允许指向同一候选内部，先删除链接本身，再删目录。首轮预检查发现这些链接后停止，核清其目标后补充显式链接验证；没有跟随链接删除其他目录。全部候选文件hash和日志归档hash在真正删除前一次性核对，非清单项不删。

保留正式data/research_lab的baseline/assets/workspace全部文件、原始模型批次understanding-live-v1/v2、intent-live及其他非候选原始文件。保留运行中六个实验室预览脚本、目录及日志，旧新闻播放器未进入本轮扫描/删除范围。保留79份既有开发脚本及非明确停用的日志，不做整目录删或全局log清除。

plan/after核对所有正式研究文件hash、大小，以及业务主库/WAL文件大小/mtime不变（不连接业务主库）；所有保留临时非日志文件hash不变，活动日志允许正常追加。既有归档证据文件不变。正式仍3计划/3批准/2运行，原失败/成功/回执不变、外发关闭。没有重新批准/启动/预览计划，没有模型或研究计算。本次自建的两组pytest夹具目录及根XML在归档后也已定向清理。

final.json确认5173/8703及8719/8721/8731/8732/8733/8734静态页面或OpenAPI均GET200，未重做此前页面业务验收。临时区剩35子目录、322文件、约6.16 MiB（含本轮少量清理脚本）。原盘点58目录/1261文件/56.19 MiB；统计差异含本轮新增脚本及自验夹具随建随清。停用日志只是移入证据目录，主要实际空间收益来自合成副本，而非删原始研究数据。

## 后续

本轮维护收口，不改变实验室业务完成度。下一步仍是先冻结受控暂存材料编号、来源确认表单和预览/人工登记的写合同，另行施工；不开放任意路径，不因清理重算或重新调用模型。原始回执/预览是否长期保留另议，不默默扩删。

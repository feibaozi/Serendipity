> 当前状态（2026-12-01）：用户已批准并完成一次有限S5，来源仅AKShare央视2026-11-30、上限20；15候选→1投14不投→1正式待审差异、0采纳。本次单次入口已关闭，未开常驻投递或调度。下方S4候选说明保留为一般边界；本次实际结果见[有限S5回执](../../audits/2026-12-01-s5-akshare-trial/acceptance.md)，后续批次不自动放行。

# 当前交付包核验

本轮仅核文档、映射、默认关闭状态、四页重点属性、六skills、证据及代码指纹、当前交接文档链接；不读取D盘/private、不联网、不启动服务、不重跑业务样例。

项目根运行：

```powershell
python v2/docs/releases/2026-11-29-personal-knowledge-candidate/verify_handoff.py
```

结果写入[本轮核验回执](../../audits/2026-12-01-s5-akshare-trial/package-verification.json)。[本轮验收](../../audits/2026-12-01-unified-candidate/acceptance.md)说明本轮范围和剩余工作。

旧verify_candidate.py及verification.json、各installation清单/回执为初次安装和当时精确哈希的历史证据。当前主库已历经获准增量更新，不能直接重用旧installed/preinstall命令作为当前部署验证，也不能用旧哈希恢复/覆盖主库。今后部署须按当时获准差异重新冻结白名单和基准。

本轮文档模板未整包下发；实际D盘写入仅本次白名单原文、提案和状态。vault为模板，知识正文以真实主库为准。包内核验不扩展用户已批准的单次S5范围。

# 2026-10-24 真实数据清理回执

数据库于北京时间05:36:20提交，05:39:12只读后验收通过。用户明确不另做完整备份，本目录仅为小型清单、hash和执行回执，不含整库副本、旧配置全文或模型原答备份。已提交删除不可承诺恢复。

## 范围和结果

| 内容 | 结果 |
| --- | --- |
| 数据库 | 项目data/serendipity_v2.db，137表，未init_db/改Schema/关闭FK |
| DELETE | 63显式操作，其中37表有删除，共272,932行；单事务提交 |
| 文件删除 | 9领域YAML、13链JSON、21生成图JSON，共43个精确路径 |
| 配置清空 | active_domains、international_mapping、theme_sector_aliases、overseas_fact_context_links；4处，模板及settings其他配置不变 |
| 保留验证 | 136表57,040,148行，流式完整行hash匹配；74项指定状态退役单列，调度表另查enabled=0 |
| 文件保护 | 68个保护文件和62个Vault文件SHA256一致 |
| 读路径 | 正式catalog.list_domains为空；network.read_network明确matching_network_not_published，无旧图谱fallback |
| 防护测试 | 6项通过：删除/退役及保护集hash、数量变化拒绝、同数量内容变化拒绝、错删除数回滚、父子顺序约束、越权源事实删除阻断 |
| 未执行 | 新领域重建、来源/LLM调用、Vault写入、整批临时文件删除、VACUUM、日批恢复 |

## 关键边界

- raw_evidence仅删16,212条可证明配置生成的记录，44,798→28,586；保留原始接口载荷和历史出处包装，不把旧related字段当新判断。
- 保留新闻1,475、intake2,836（含1,361过期墓碑）、归档索引1,131、来源观测446、采集水位2；内容和实际时间未改变。
- 保留Choice历史成员35,753,140、个股日线2,666,225、财务154,128、异常登记6等全部源事实。492市场观测快照含原始行情，纠正F0粗分类后保留，旧市场环境评分退出。
- 六知识表内容与行数14/73/34/3/12/10不变。引用闭包保留9关系、48解释、63模型任务、22审核事件、8相关性、5质量审核、2研究提案、7原证据；关系superseded、任务退出成功缓存、提案rejected，共74项。原回答与出处不改，不作为新标准链成功结果。
- 156旧pipeline退出；启动器本项目三个服务auto_restart=false、数据库调度关闭。其他项目未处理。自动知识编译继续暂停。
- L2/L3缓存核实为源事实/新闻metric，未整库清空。40篇长期基线、47个开发者小样本文件、凭据、模板、通用规则和归档文件保护。378项临时清单另议，本轮不批量执行。
- 无备份、无VACUUM、无手工WAL/SHM删除；DB文件不保证即时缩小。F2/F3完成不等于F4—F6的新领域/整链运行验收完成。

## 可追溯文件

- [manifest.json](manifest.json)：实际137表清单、逐表条件/数量、保护引用、精确文件与原指纹。
- [deletion-input-hashes.json](deletion-input-hashes.json)：待删行全内容指纹，拒绝同数量内容变化。
- [preserved-expected.json](preserved-expected.json)：允许74项退役状态后的预期保留集hash，无原文载荷副本。
- [database-committed.json](database-committed.json)：真实提交时间、逐表删除数量、状态变更、事务内保留集hash及外键结果。
- [files-deleted.json](files-deleted.json)：43文件逐项删除回执。
- [configuration-reset.json](configuration-reset.json)：4配置重置前后hash；[settings-protected.json](settings-protected.json)为settings除active_domains外的语义hash。
- [verification.json](verification.json)：提交后全表行数/结构/外键、文件保护及真实只读路径检查。
- [retained-reference-scan.json](retained-reference-scan.json)：保留来源run引用交叉核查；其结果需结合manifest中知识/Vault引用闭包，不单独当全部引用证明。
- [process-check.json](process-check.json)：删除前无项目写入进程/监听的实际检查。

以上回执不应被当成可重放的DELETE脚本。下一步从当前统一创建入口重建代表领域，保持先建图谱、后处理留存原文、再恢复日批的顺序。

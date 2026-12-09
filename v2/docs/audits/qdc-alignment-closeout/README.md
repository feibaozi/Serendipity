# QDC 统一双库与全站业务模块对齐总对账报告（包 S0–S9 正式收口）

- **收口日期**：2026-12-10
- **执行依据**：`v2/docs/handbook/08-qdc-alignment-construction-sop.md`（包 S0 → S9 全量顺次验收收口）
- **正式运行环境**：`http://127.0.0.1:8703/`（后端，加载 `.env`）+ `http://127.0.0.1:5173/`（前端，Vite 代理至 `8703`）
- **当前生效双库**：
  - 市场事实库：`SERENDIPITY_MARKET_DB=D:\数据\SerendipityDATAbase\qdc_market.sqlite`（`1,670,512,640 B`，9 域 `6,050,032` 修订行，最新日 `2026-12-08`）
  - 业务应用库：`SERENDIPITY_APP_DB=D:\数据\SerendipityDATAbase\serendipity_app.sqlite`（`1,717,583,872 B`，28 张白名单表三层外键 `73,275` 行，较原 40.1 GB 压缩 95.9%）
  - 封存多 Agent 开关：`SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0`（0 多 Agent 路由、0 多 Agent 后台轮询线程）
  - 自动后台调度：`scheduler_runtime_v2.enabled = false`（仅显式手动触发）

---

## 一、全站包 S0–S9 施工验收总览（四级证据分记）

| 包号 | 范围 | 证据等级 | 关键实测结论 |
|---|---|---|---|
| **S0** | 多 Agent 物理隔离 + `amount=yuan` 实证 + 双库配置化 | `离线单测` + `合同锁定` | 13/13 单测过；15/15 `amount=yuan` VWAP 实证落入 `first-contract.md`；默认 0 多 Agent 路由/线程，`=1` 可完整还原 |
| **S1** | `qdc_market.sqlite` 9 域首装与查询门面（G1） | `离线单测` + `隔离实数验收` + `D 盘建库` | 2026 全年 9 域 `6,050,032` 行，`integrity_check=ok`，二次空跑 `0.549 s`（`inserted=0/revised=0`），12-08 5,656 股截面查询中位 `189.6 ms` |
| **S2** | `serendipity_app.sqlite` 28 表选择性迁移（G1） | `离线单测` + `隔离实数验收` + `D 盘建库` | 28/28 表行数与 SHA-256 100% 一致，`foreign_key_check=[]`，两域图谱 `revision 3`（90 对象 / 196 边）`ready` |
| **S3** | M1 市场宽度/环境/东财 1,094 板块/简报与包 7 收口 | `离线单测` + `隔离实数验收` + `浏览器实显` | 12-08 真实宽度（`5,302/318`，涨停 111 / 跌停 10 / 炸板 28 / 15,686.67 亿）、环境 `81.23`、东财 1,094 板块解锁；简报切日不吞键不回弹越界降级刷新同版 |
| **S4** | M4 个股评价 `stock_fact_rule_v3`（5 域原生） | `离线单测` + `隔离实数验收` + `浏览器实显` | 5 类边界单测全过（含 ST/停牌/新股权重重归一化不填 0/跨除权）；`600519 @ 2026-12-08` 耗时 `43.6 ms`（`69.13 B`，`current_revision` 提示） |
| **S5** | M4 研究 T+5/10/20 结算与静态回测 | `离线单测` + `隔离实数验收` + `浏览器实显` | `hfq/raw` 复权与 `cn_factor_daily.close_hfq` 收益率偏差 `< 0.01 pp`；`a_share_fact_check_v2` 真实涨跌停/ST/停牌审计；默认基准 `000300.XSHG` 与申万归因全过 |
| **S6** | M2 权威身份 + M3 新闻双分支守卫 + 包 8（G3） | `离线单测` + `隔离实数验收` + `部分真模型实测` | 18/18 单测过；`intraday_strict=True` 0 调用阻断 vs `mode="eod_research"` 标注 `intraday_usable=False`；详单见 `v2/docs/audits/qdc-alignment-s6/README.md` |
| **S7** | M7 管理页 QDC 9 域水位中心 + `main.tsx` 渐进拆分 | `离线单测` + `隔离实数验收` + `浏览器实显` | 只读水位 API `/api/v2/{scheduler,history}/qdc-watermarks` + 显式 `qdc_platform_sync`；入管理页 0 写库、0 旧全库扫描；`main.tsx` 拆出 3 个 `features/` hooks（8,550 → 8,272 行） |
| **S8** | M5 单 Agent 接统一库 + 正式容器执行（G4）+ 主前端入口 | `离线单测` + `真 Docker 隔离/正式执行` + `正式浏览器实显` | `prepare_dataset` 零复制、开发容器零 `/inputs` 挂载；获 G4 批准后完成 `qdc-s8-amount-yuan-202612`（`plan_id=41c3b6cfab9e…`）无网容器唯一执行（6/6 日 `600519.XSHG` VWAP 全部落入 `[low,high]`，3 份成果，二次启动 0 重算，`closed=false`）；`/?tool=research-lab` 接入 `/api/v2/single-agent/*`；修正 `research-runtime/README.md` 2 处滞后 |
| **S9** | M6 Obsidian 图表（G5）+ 备份 + 正式切源总对账（G2） | `离线单测` + `隔离实数验收` + `正式双库运行` | `live_chart.py` 适配 `qdc_market.sqlite`（切窗 0 增归档、旧版回查通过）；D 盘双库一致性备份落盘校验；获 G2 切源后正式 `8703/5173` 全站 8 大界面总对账全过 |

---

## 二、正式 `8703 / 5173` 全站端到端总对账结果（证据等级：`正式双库运行`）

在正式 `http://127.0.0.1:5173/` → `http://127.0.0.1:8703/`（直连 D 盘统一双库）执行全程只读真实浏览器验收：

| 业务界面 | URL 入口 | 实测结果 | 关键观测数据 |
|---|---|---|---|
| **1. 今日工作台 / 每日简报** | `/?view=workspace` | **通过** | `2026-12-08` 简报正常（主升环境 `81.2/100`、宽度 `5,302/318`、成交额 `1.57 万亿元`、`AI服务器`） |
| **2. 市场发现** | `/?view=discovery` | **通过** | `2026-12-08` QDC 东财已发布板块 **1,094 个** 正常渲染（HTTP 200） |
| **3. 领域研究** | `/?view=domain` | **通过** | `ai_server`（33 节点 / 18 股、`HBM高带宽内存 70.4`）与 `data_center_infrastructure` 均正常（HTTP 200） |
| **4. 个股研究 v3** | `/?view=research&section=profile` | **通过** | `600519.XSHG @ 2026-12-08` 显示 `stock_fact_rule_v3`（`69.1 / B`、`1502.00`、`ROE 24.47%`、`current_revision`）；越界缺数日 `2025-01-02` 优雅降级、0 5xx、0 外部行情请求 |
| **5. 回测复盘** | `/?view=backtest` | **通过（只读）** | 默认基准 `000300.XSHG 沪深300`，支持 `hfq / raw` 复权切换，0 非 GET 写入 |
| **6. 系统管理 QDC 水位中心** | `/?view=admin` | **通过** | `GET /api/v2/scheduler/qdc-watermarks`（200）展示 9/9 域就绪（`6,050,032` 行、`2026-12-08`、`0` 暂停、`自动调度 已关闭（手动）`）；旧多源维护折叠区默认收起（`open=false`）；入页 **0 写请求、0 旧全库扫描** |
| **7. 可视化图谱工作台** | `/?tool=visual-workbench` | **通过** | `/api/v2/workbench/{graph,articles,trace}` 全 200，实显 `90 标准对象 · 196 业务边 · 图版本 3` |
| **8. 单 Agent 研究实验室** | `/?tool=research-lab` | **通过** | 默认页 `单 Agent 会话`（28 会话，`0` 调用封存 `/api/v2/research-lab/*`）；`qdc-s8-amount-yuan-202612` 实显 `已交付（未结项）`、3 份下载链接与 6 日 VWAP 报告；`QDC 发布数据目录` 实显 `qdc.stock_daily`（`publication_id=3`、`5,926` 标的、`amount_yuan(yuan)`） |

- **被动网络与运行时核验**：
  - 全程 `HTTP 5xx = 0`、`非本地外部行情 API 请求 = 0`、`浏览器控制台错误 = 0`、`非 GET 写请求 = 0`；
  - 正式 `8703` 实测 `/api/v2/research-lab/assets` 返回 `404`（封存多 Agent 路由物理未挂载，0 多 Agent 后台轮询线程）；`scheduler_runtime_v2.enabled = false`；
  - 全套后端回归（S0–S9 + `platform_daily_store` + `platform_news_import` + `daily_research_brief`）：**68/68 通过**；前端 `tsc -b && vite build` 通过。

---

## 三、切源前 SQLite 一致性备份与红线零修改证明

1. **一致性备份目录**：`D:\数据\SerendipityDATAbase\backups\2026-12-10-pre-g2\`（`manifest.json` 留存）：
   - `qdc_market.sqlite`：`1,670,512,640 B`，`PRAGMA integrity_check=ok`，SHA-256 `56525369ede4a9bf1edca275bab05bcc0a76ae702683790f453d7d1cc837380a`
   - `serendipity_app.sqlite`：`1,717,583,872 B`，`PRAGMA integrity_check=ok`，SHA-256 `a48d8e75f3c039affaf2aaed20d2290eae27629cd88edf74f4c6b2469c7387a7`
2. **核心受保护资产字节级/时间戳零改动证明**：
   - 原 `data/serendipity_v2.db`：`40,104,873,984 B` / `2026/11/10 5:11:00`（丝毫未变，移除 `.env` 新增 3 行即可秒级无损回滚）
   - `D:\数据\SerendipityDATAbase\daily-pilot.sqlite`（`32,768 B` / `2026/12/8 11:36:25`）与 `reference-pilot.sqlite`（`53,248 B` / `2026/12/8 11:25:04`）均未改动
   - `D:\数据\QDCData`、`D:\个人知识库`（四重点页正文与 `private` 目录）全程只读/零改动
   - 已清理全部 `_tmp/qdc-alignment-*` 临时演练目录

---

## 四、已知边界与后续按需演进项（如实披露）

1. **包 S6 外部模型账户余额/权限**：`cls_2552569` 已完成真实 `source_low` + `driver_eligibility` + 4 批/99 任务 DeepSeek 筛选，并复用真实冻结画像验证下游两域投影去重/报告引用/二次 0 调用；待外部充值 DeepSeek（消除 402）与修复 Ark 权限（消除 403）后可补跑 1 次单篇真模型轻导航。
2. **Obsidian 桌面 GUI 内嵌目视**：本机已确认 `obsidian-1.15.1.asar` 安装且 `live_chart.py` 针对真实 `qdc_market.sqlite` 的回环图表 HTML/ECharts/多窗口无增归档/旧版回查全部验证通过；后续用户打开 Obsidian 桌面端手动启动图表服务时即可直接内嵌查看。
3. **单 Agent 会话结项权**：新会话 `qdc-s8-amount-yuan-202612` 与既有未结项会话均保持 `closed = false`，保留人工审阅与结项权。
4. **自动调度**：`scheduler_runtime_v2.enabled` 保持 `false`，后续按需通过管理页显式触发 `qdc_platform_sync`。

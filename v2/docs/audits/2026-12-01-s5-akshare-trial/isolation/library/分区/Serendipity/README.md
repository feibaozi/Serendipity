# Serendipity 分区

[唯一入口](../../入口区/Serendipity/) · [读者首页](首页.md) · [主库规则](../../README.md)

核心资料物理目录为 长期页/资产、长期页/产业链、长期页/市场。首批四份资料均有带信息截止日、原文链接、事实边界与区间判断的首次基线；后续按独立原件维护，来源迟到或不足时明确留缺。

## 首批核心资料

| 核心资料 | 类型 | 当前关注范围 |
|---|---|---|
| [市场整体环境](长期页/市场/市场环境.md) | 市场 | 中国市场及有明确传导关系的全球环境，带截止日与区间判断 |
| [黄金](长期页/资产/黄金.md) | 资产 | 国际与人民币计价，分清现货、期货、ETF和矿股 |
| [国际原油](长期页/资产/国际原油.md) | 资产 | Brent、WTI及境内SC对照，跟踪供需与价格传导 |
| [昇腾产业链](长期页/产业链/昇腾产业链.md) | 产业链 | 阶段、环节、瓶颈、传导与重要历史 |

| 任务 | Skill |
|---|---|
| 独立材料、版本与证据 | [input](skills/input/SKILL.md) |
| 主体、商品、项目阶段 | [asset](skills/asset/SKILL.md) |
| 发展、瓶颈、传导与历史 | [chain](skills/chain/SKILL.md) |
| 有截止日的区间判断 | [market](skills/market/SKILL.md) |
| 新闻准入 | [select-serendipity](skills/select-serendipity/SKILL.md) |

创建核心资料读 [create-core-material](../../维护规范/skills/create-core-material/SKILL.md)。维护只消费已登记入口与相关来源，不把产物、日志或 private 当输入。普通页更新维护段，整页 更新需审核: true 时提交用户审核，开发测试审批仅限隔离副本。

精选规则为 personal-selection-v1。新闻须在已启用关注范围内、有长期价值增量且依据可定位。当前仅新闻输入启用；研究范围外，不读取、不筛选、不投递。更正或撤回此前已投新闻时，维护 Agent 以当前新闻正文证据自行关联精确旧版，筛选器只验证并记录关系，不改写原件。缺少准确旧版时待核。暂无核心资料的已启用主题可先收纳，建档仍由用户决定。

当前只有新闻端输入在设计范围内；研究输入暂不启用。新闻默认存留14天，明确收藏和支撑长期判断的原件及其版本链不受期限清理。过期材料由Agent核依赖并列给用户审核，未经用户决定不删除。图表支持手动启动 Serendipity V2 只读预览；图表轮询数据库，完整指标数据指纹变化才另存JSON全量快照及简短Markdown说明；切窗口或跨日不新增。真实新行情入库到曲线变化尚待实测。正式新闻投递与系统调度保持关闭。

## 动态图手动预览

在 Serendipity 项目根目录启动本机服务，保持该终端运行；退出时按 Ctrl+C。服务只绑定 `127.0.0.1:8874`，只读 `data/serendipity_v2.db`，不会改写数据库。Obsidian 页面读取 `/chart/gold`、`/chart/crude` 和 `/chart/market`；市场页可切换沪深300、A股上涨家数占比和美国DGS10外部参照。窗口可选近一年/近五年，质量未通过的点不会画入曲线。

```powershell
Set-Location 'C:\Users\hexi\Desktop\VScode\Serendipity'
python -m scripts.obsidian_market.live_chart --source-mode serendipity-v2 --database data\serendipity_v2.db --archive 'D:\个人知识库\分区\Serendipity\来源\动态图版本' --library v2\frontend\node_modules\echarts\dist\echarts.min.js
```

当前库内数据截止日较旧，图表会显示各自有效截止日和距今天数。绑定范围及缺失候选见各核心资料页与项目内图表接入回执（v2/docs/audits/2026-11-30-serendipity-db-charts/acceptance.md）。该命令是手动预览，不启用常驻、新闻投递或系统调度。


当前规则（2026-12-01）：首批市场环境、黄金、国际原油、昇腾产业链全部为重点资料，更新需审核:true；先生成差异，由用户审核，开发批准仅限隔离副本。private暂按禁读规则执行。当前S4，正式新闻投递和调度关闭。图表历史归档已安装；新归档仅指标完整数据变化新增，切换窗口不新增，旧历史保留。


AKShare央视正常实时窗口已在项目隔离区走通日级准入与Agent接手，正式传输仍关闭。Relay端点404是独立阻点，不阻塞这项已验证能力。隔离差异不复制进主库，正式更新从当时主库基准重新提审。

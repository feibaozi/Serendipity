# 新闻发布时间契约核实（S4，2026-12-01）

本次依据为项目已明确的入库/比较契约，不声称重新验证了供应商对实际发布时刻的保证。设计文档 `2026-09-22-news-policy-overseas-obsidian-integration-plan.md:5931,5952,6073` 明确：来源无时区按上海解释，系统生成时间无时区按UTC；原始显示时间保留。`data_history/news.py:120-125`及`evidence/eligibility.py:10`实际执行该约定；Datahubco导入`datahubco_news_import.py:36-56`单独明确上海解释。

| 精确来源ID | 发布时间语义 | 隔离处理及依据 |
|---|---|---|
| datahubco/news | published_at，带时分秒但常无偏移 | 依项目源时间契约按上海解释，转UTC；不是fetched_at |
| tushare_relay/news | router的news接口取datetime/pub_time，src=cls | 同上，仅此精确来源白名单；不是根据“国内新闻”推断 |
| local/news_policy_raw_v2 | 已存源发布时间；样本raw_json可见上游datahubco/news | 沿现有入库身份/比较的源时间约定；不以读取/first_seen时间替代 |
| akshare_news/news_cctv | 请求日期对应原始date，入库补零点 | 保留日级精度与上海当天半开区间，hold，不制造精确发布时间 |
| tushare_relay/cctv_news | 按date逐日请求，原始字段只有日期 | 同上；router还明确其正文为summary-only |
| tushare_relay/anns_d_pdf | 公告ann_date转published_at，入库补零点 | 同上；PDF读取时间不冒充公告发布时刻 |

来源路径：`data_sources/router.py:_normalize_news_record/_read_tushare_relay_text/_read_akshare_news_cctv`；`news_policy/tushare_relay_announcements.py:125`；`data_history/news.py:_normalize_published`。router截到19字符可能丢失偏移，本次不修改生产路由；准备层保留库内原始字段，无法据此恢复已丢失信息。此白名单只复用已确认项目契约，未知源无偏移必须拒绝；显式偏移以原值为准转UTC。

只接受来源发布时间，不处理fetched_at/first_seen等系统时间。纯日期不是瞬时事实；半开区间仅表达日级日期边界，不表示零点发布。本轮将日期材料hold，后续若要支持日级材料准入，需设计按日期展示/比较的流程，不通过伪造瞬时字段绕过。

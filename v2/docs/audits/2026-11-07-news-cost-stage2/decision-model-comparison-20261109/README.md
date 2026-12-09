# GLiClass 多语言版与 OpenJev 隔离对照

审计日期：2026-11-09。状态：小范围测试完成；均未通过直接替代 JEV 的准入要求。正式系统、数据库、配置、调度和 Vault 不变。

## 目的与边界

复用已有冻结新闻和实验对象，检查漏召回、选项顺序、输入容量和实际本地推理成本。允许适度多选，但不能用全部纳入或全部排除获得表面上的顺序稳定。未训练、未搜索阈值、未调用付费模型 API。

实验脚本、虚拟环境和中间结果位于项目 `_tmp/decision-model-lab-20261109`；模型权重位于 `D:/Serendipity_models/decision-lab-20261109`，避免占满 C 盘。此目录归档脚本、输入、原答、统计和环境记录，不归档依赖或大权重。

## 固定模型与环境

| 项目 | OpenJev | GLiClass |
|---|---|---|
| 发布权重 | heman10x/rlcd-modernbert-151m | knowledgator/gliclass-multilang-ultra |
| revision | 8af2496eb63c7fa66d7d234e1f62629380030eb4 | 33c3ffec64056b0d37173d2dd90b885ac29b72c3 |
| 参数量/精度 | 151,378,177 / FP32 | 1,708,243,970 / BF16 |
| 有效运行环境 | Transformers 5.17.0；官方 DecisionEngine | Transformers 4.57.6；gliclass 0.1.17 |
| 本轮输入限制 | 官方引擎默认 512 token | 测试 pipeline 1024 token，非模型硬上限结论 |

本机 RTX 5060 Laptop 8GB；共享 Torch 2.13.0+cu130、Python 3.13.8，未修改共享安装。OpenJev 使用官方源码 commit `30f15564821626ca5c1ad5b2638c4eb7078787dd`，明确加载发布任务权重和校准器，143 个 checkpoint 张量与加载结果逐项一致。

GLiClass 首次在 Transformers 5.17.0/gliclass 0.1.22 下有 embedding 缺失/绑定警告，24 次输出保留但不计入质量结论。新隔离环境加载缺失/额外/不匹配列表为空，shared/input embedding 与发布权重经 dtype 转换后相等。仅在该进程禁用不使用的 Deberta 导入 JIT，以避开共享 Torch/Python 的 IndentationError；未修改库源码。旧环境加载核查另遇 WinError 1455，不得据此认定模型本身有缺陷。有效环境仍有通用 Mistral tokenizer 警告；已检查实际 tokenizer 为 Unigram/Metaspace，未擅自修改 tokenizer。

## 步骤与结果

1. 固定原光迅科技澄清新闻及 6 个控制对象，3 个明确相关、3 个无关；另外 8 个原始边界 JSON 任务只做容量检查，无人工真值。
2. 二分类分别运行完整新闻、标题诊断以及选项正反序；OpenJev 增加已有英文翻译诊断，避免仅凭中文结果归因。
3. GLiClass 改用其原生多标签对象选择方式，对同一 6 对作适配诊断。
4. 扩展至已有 9 篇跨行业新闻、6 对象，共 54 对，分别测试完整描述标签和名称标签；固定 sigmoid 阈值 0.5，不按参考答案调参。

| 测试 | 明确正例保留 | 无关误纳入 | 正反顺序变化 |
|---|---:|---:|---:|
| OpenJev 中文全文二分类 | 0/3 | 0/3 | 0/6 |
| OpenJev 英文全文二分类 | 0/3 | 0/3 | 0/6 |
| OpenJev 标题二分类 | 正序1/3，倒序0/3 | 0/3 | 1/6 |
| GLiClass 有效环境全文二分类 | 3/3 | 3/3 | 0/6 |
| GLiClass 原生6标签 | 3/3 | 0/3 | 全文与标题合计0/12 |
| GLiClass 扩样：描述标签 | 正序0/5，倒序1/5 | 0/2 | 1/54 |
| GLiClass 扩样：名称标签 | 5/5，两种顺序一致 | 2/2 | 2/54 |

扩样只有 10 对历史开发参考：5 个必须召回、3 个值得研究、2 个应排除；其余 44 对未标注，不能当负例，也不能计算 54 对整体准确率。描述标签对 3 个值得研究对象均未保留；名称标签只保留 1/3。名称方案误纳入的两个参考为医疗器械新闻→药物研发、核电采购新闻→储能。上述是小样本诊断，不代表总体行业准确率。

描述标签包含 scope/products/applications/not_implied；名称标签只保留名字。差异说明输入表达对效果影响显著，不证明长画像天然无效。原生多标签的成功也不等价于“新闻＋有向关系＋必要条件”的传播判断通过。

## 截断与成本

所有输入先分词检查，超限拒绝执行，不静默截断。原 8 项边界 JSON 在 OpenJev 为 3777–7794 token，在 GLiClass 为 2458–4686 token，均超过本轮 pipeline 设置，未做模型判断。容量失败不能当语义错误；标题诊断减少了信息，不能视为全文等价替代。

| 有效测试 | 中位模型调用时间 | 峰值 allocated 显存 | 输入 token |
|---|---:|---:|---:|
| OpenJev 中文全文，每对象一次 | 29.1ms | 646MiB | 476–506 |
| OpenJev 英文全文，每对象一次 | 17.2ms | 638MiB | 243–255 |
| GLiClass 全文二分类，每对象一次 | 28.7ms | 3318MiB | 230–242 |
| GLiClass 原生6标签，每新闻一次 | 30.4ms | 3334MiB | 166–310 |
| GLiClass 扩样描述，每新闻6标签 | 81.8ms | 3475MiB | 470–679 |
| GLiClass 扩样名称，每新闻6标签 | 34.4ms | 3343MiB | 140–349 |

累计真实前向 124 次：OpenJev 36、GLiClass 旧环境24（排除）、有效二分类24、原生控制4、描述扩样18、名称扩样18。有效100次。跨运行共有48项超限拦截，是同8项边界在不同环境/顺序重复检查，不能算48篇新闻。

无付费 API 费用；本地仍有下载、磁盘、显存、电力与维护成本，未测电费。两模型权重合计约4.02GB；下载和首次部署时间不计日常推理耗时。表中单对象和6标签包工作量不同，不作等价吞吐比较，未做高并发/全图/全天成本验收。显存为框架 allocated 峰值，不是整机总显存占用。

## 结论与后续

- OpenJev：当前冻结版本在基本正例上即漏选；英文复核和权重一致性检查未解决。不继续围绕个例修提示词，不接正式链。
- GLiClass：原生主题/对象名称召回值得作为独立粗召回候选保留，但描述扩样漏选、名称扩样误选与顺序变化并存；尚不能替代 JEV 条件化传播决策。
- 当前不扩跑全图。下一步应先决定是测试更强的低推理判断基线，还是允许将 GLiClass 限定为补充召回通道；不能把后者包装成已找到决策模型平替。
- 已完成用户要求的小范围隔离验证，不需要用户人工点击验收。

## 复现与证据

- `comparison-summary.json`：各组计数、耗时、显存、输入长度。
- `breadth-pair-comparison.csv`：扩样逐对标签、分数、正反顺序对照；未标注保持空白。
- `artifact-manifest.json`：归档文件清单及校验信息（不包含本说明与后续文档更新）。
- `run_compare.py`、`test_native_labels.py`：固定输入装配与调用；`verify_openjev.py`：权重核查；`summarize.py`：离线统计。原始输出与失败记录均保留。

官方来源：[GLiClass 权重](https://huggingface.co/knowledgator/gliclass-multilang-ultra)、[GLiClass 源码](https://github.com/Knowledgator/GLiClass)、[OpenJev 权重](https://huggingface.co/heman10x/rlcd-modernbert-151m)、[OpenJev 固定源码](https://github.com/Heman10x-NGU/Verdict-open-jev/tree/30f15564821626ca5c1ad5b2638c4eb7078787dd)。模型适用性结论来自本次本地实验，不来自官方宣传指标。

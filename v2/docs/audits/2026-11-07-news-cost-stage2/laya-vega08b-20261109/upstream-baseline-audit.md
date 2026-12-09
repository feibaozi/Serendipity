# 上游资料与数值路径核查（2026-11-09）

## 本轮结论

没有找到能解释全部现象的已确认上游bug。进一步排除GPU低精度、聊天模板差异、noul/boolean提示类型名称变化作为本4例错误的单独解释。当前默认零样本组合未满足本任务要求，但不能将“尚未复现作者总体指标”说成作者指标错误。

## 文献与版本证据

- 固定抓取vegaml仓库commit `268f6d47b4035cf06fd9cb229d11dc113fd348df` 的eval文档、benchmark README和Kaggle notebook；另存HF模型历史、固定revision评估报告及universal配置。9份资料获取成功，manifest记录URL及SHA256。
- Notebook公开基线使用vegaml0.8.0/Transformers5.19.0/Torch2.11.0+cu128/Numpy2.1.3/Python3.13.15；早于当前Vega-U模型2026-10-17/18发布。这不是当前vegaml0.15.0+Vega-U组合的完整可复现环境声明。不能只把本地Transformers升到5.19就声称严格复现，更不应为此重装全局CUDA。
- 当前Vega-U eval_report给汇总准确率、校准和数据源指标，不包含本4个意图例句的逐项预期概率，也没有公开训练reader精确revision。universal配置提供本地Kaggle路径和模型名，不足以确定训练权重身份。
- reader公开提交历史截至2026-03-02，之后可见最近提交主要为README；降低了“近期自动换了权重”的可能性，但不能证明作者训练时本地副本与我们的文件完全一致。
- 仓库Training Data问题#37无回复；此次检查的issues/PR列表中没有可据以直接确认本现象的修复说明。未向作者发帖，不把代码审查范围说成穷尽全项目。
- 作者eval文档明确：公开评测不代表用户业务；准确率低需训练任务头，校准差才是重新校准问题，建议先用独立标签评估。这说明默认零样本不保证迁移成功，而不是允许用当前测试6例拟合后自行验收。

## 两组实际诊断

| 样本 | CUDA/bfloat16基线true概率 | CPU/float32 | 只将提示中的boolean改为noul |
|---|---:|---:|---:|
| 英文正例 | 0.001368 | 0.001370 | 0.001285 |
| 英文负例 | 0.000417 | 0.000433 | 0.000344 |
| 中文正例 | 0.083017 | 0.083415 | 0.033244 |
| 中文负例 | 0.021193 | 0.019778 | 0.004301 |

CPU组实际reader dtype=torch.float32、device=cpu、单线程；未更换模型和输入。类型名称对照只在实验进程覆盖 `_api.build_prompt` 的呈现词，未改engine qtype、选项顺序或任何安装包文件。名称改变影响概率，但不改变本组结论，不采纳为修复。

新增8次本地API调用，无付费模型请求。token和时延在原始响应中，未重跑旧成功结果。没有进行金融扩样。

## 模板检查

下载时没有单独保存chat_template.jinja，故本轮与固定官方revision单独文件逐字比较。它和已加载tokenizer_config内嵌模板**完全一致**。原生生成对照没有因为缺该独立文件而用错模板。Vega本身使用Observation/Measurement模版而非聊天模板，两者不能混为一谈。

## 可行动的收口

已准备仅含官方公开例句的 `upstream_minimal_repro.py`，可在作者环境核对CPU/CUDA概率；不包含项目新闻、画像、数据库或密钥，也未自动发给作者。需要作者提供与当前Vega-U匹配的依赖/reader revision，或同输入的中间特征/概率，才可继续定位到具体上游实现差异。

在此之前不再反复换提示词“刷过”这6例，不将review全保留当质量达标，不立即换模型，也不承诺只加校准就能解决。若用户决定走任务适配，应另立训练/留出集再测轻量任务头；这是新的方案选择，不是本次已完成的修复。

引用：
- https://github.com/NandhaKishorM/vegaml/blob/268f6d47b4035cf06fd9cb229d11dc113fd348df/docs/evals.md
- https://github.com/NandhaKishorM/vegaml/blob/268f6d47b4035cf06fd9cb229d11dc113fd348df/notebooks/vega_benchmark_2xT4.ipynb
- https://huggingface.co/nandakishorm/vega-U/blob/4d2050287982ca7a7bb0c22fd19a389f5f94474e/eval_report.json
- https://github.com/NandhaKishorM/vegaml/issues/37

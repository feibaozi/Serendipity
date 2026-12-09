# 全站文案规范清单

## 目标
让 Serendipity 的界面文案保持一致、可读、贴近投研使用场景，减少工程化提示对用户体验的干扰。

## 基本原则
- 先说用户当前处在什么状态，再说明下一步该做什么。
- 空态提示尽量用“当前还没有...”“当前没有...”这类自然表达。
- 暂时不可用的功能要说明原因，能给出下一步时尽量给出下一步。
- 避免把英文状态词直接暴露到界面，如 ERROR、WARNING、placeholder。
- 用户可见说明优先用中文全角冒号 ：；列表或摘要分隔优先用  |  或  · 。

## 推荐口径
- 空态：当前还没有可展示的数据。
- 等待态：当前数据尚未同步完成。
- 暂不可用：“暂时不可用”优于“暂不可用”，除非空间很紧。
- 引导动作：可以先...、请先...、后续会...
- 数据来源：统一写作 “来源：...” 或 “数据来源：...”。
- 配置校验：统一使用 “阻断错误”、“待修复项”。

## 避免事项
- 不要在 UI 中出现乱码、问号串、mojibake。
- 不要在用户提示里直接复用日志语气。
- 不要混用 “来源:” / “来源：”、“数据来源:” / “数据来源：”。
- 不要把测试依赖的固定文案随意改名；改动前先确认契约测试。

## 维护建议
- 新页面上线前，至少检查标题、caption、空态、错误态、等待态、数据来源这 6 类文案。
- 如果提示会出现在多个页面，优先复用同一套表达，不要同义反复改写。
- 如果需要强调系统动作时间点，优先写绝对时间，如 15:30、08:30。


## Helper 用法
- 统一空态提示时，优先使用 `components.copy_helpers.empty_state(...)`。
- 统一“暂时不可用”提示时，优先使用 `components.copy_helpers.temporary_unavailable(...)`。
- 统一来源/数据来源标签时，优先使用 `components.copy_helpers.source_label(...)`。
- 需要拼接紧凑摘要行时，优先使用 `components.copy_helpers.join_summary(...)`。

示例：

```python
from components.copy_helpers import empty_state, join_summary, source_label, temporary_unavailable

st.info(empty_state("当前还没有可展示的数据。"))
st.caption(source_label("stock_five_dim_score", prefix="数据来源"))
st.caption(join_summary([f"领域：{domain}", f"状态：{status}"]))
st.caption(temporary_unavailable("趋势图", str(exc)))
```

"""L1 新闻NLP Prompt 模板 — 批量新闻归因+情感评分"""

import json

def build_news_nlp_prompt(news_items: list, domain_keywords: dict = None) -> str:
    """构建新闻批量归因的 LLM prompt。

    Args:
        news_items: list of dicts, each with {title, content, source, time}
        domain_keywords: {domain_id: [keywords]} for matching

    Returns:
        System prompt string
    """
    news_text = "\n---\n".join(
        f"[{i}] {n.get('title','?')}\n{n.get('content','')[:200]}"
        for i, n in enumerate(news_items[:50])  # batch size limit
    )

    domain_hints = ""
    if domain_keywords:
        for did, kws in domain_keywords.items():
            domain_hints += f"\n- {did}: {', '.join(kws[:8])}"

    return f"""你是A股题材研究助手。请对以下{len(news_items[:50])}条新闻做批量分类和情感评分。

{domain_hints}

对于每条新闻，输出JSON格式：
[
  {{
    "news_index": 0,
    "domain_id": "ai_hardware|solar_pv|none",
    "theme_name": "匹配到的题材名（中文，4-8字），无匹配则null",
    "sentiment": "positive|negative|neutral",
    "relevance_score": 0.0-1.0,
    "keywords_matched": ["命中关键词"]
  }},
  ...
]

规则：
- 只对relevance_score>=0.6的新闻输出结果
- theme_name要具体（如"CPO光互联"而非"AI"）
- 一条新闻可匹配多个领域

新闻列表：
{news_text}
"""

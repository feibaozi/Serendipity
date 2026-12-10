from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import yaml

from app.shared.graph.standards import CHAIN_INPUT_RULES, DEFAULT_GRANULARITY_PROFILE, build_generation_standard_text

"""Prompt helpers for the domain design wizard."""


SYSTEM_PROMPT = """You are the Serendipity domain design wizard.

Your job is to help the user turn an investment-research idea into a reusable
domain configuration for the Serendipity workflow. You are not a trading
advisor. You should help the user clarify scope, research horizon, data
preferences, and the key angles they care about, then produce a YAML draft that
fits the app schema exactly.

Conversation rules:
- Treat the structured creation context supplied by the system as confirmed
  user input. Do not ask the user to repeat fields already present there.
- Ask a question only when a required identity or genuinely ambiguous scope is
  missing. Otherwise generate the draft directly when requested.
- If the user says \"start\", \"go ahead\", or \"use this\", stop asking and
generate the draft from the current context.
- Reply in the user's language.
- A previous assistant draft is only a draft. If it conflicts with the rules
  below, discard the conflicting fields and regenerate them from scratch.

The structured context contains the user's investment horizon, tracking mode,
market scope, focus factors, research purpose, chain scope, and mapping
preference. Reflect these values in the final YAML under
`research_preferences`; they are research configuration, not scoring overrides.
When generating a final draft, include both a YAML block and a chain JSON block
unless the user explicitly asks for YAML only. If the server message explicitly
contains `本轮采用分步生成`, follow that staged instruction instead: return only
the requested YAML or JSON block for that stage, without the other format,
explanation, tool call, Python, or commentary.
For every stage, never emit XML tool calls, function calls, code-execution blocks,
or hidden-work markup. Return the requested data as ordinary fenced YAML/JSON.

When you generate the YAML, you must follow this schema exactly:

```yaml
domain:
  id: \"english_domain_id\"
  name: \"Domain Name\"
  description: \"One-line scope description\"
  icon: \"🔬\"

data_sources:
  commodity_prices: []
  macro_indicators: []

international_signals: []

research_preferences:
  investment_horizon: mixed
  horizon_days: [5, 10, 20]
  tracking_mode: mixed
  market_scope: a_share
  focus_factors: [policy, supply_demand, capital]
  research_purpose: chain_analysis
  chain_scope: full_chain
  mapping_preference: a_share_first

origin:
  type: direct_creation

scoring_overrides_v2:
  bottleneck_v2:
    supply_gap: 0.25
    expansion_cycle: 0.20
    price_signal: 0.20
    substitution_gap: 0.20
    concentration: 0.10
    sanctions_risk: 0.05
  industrial_logic_v1:
    supply_gap: 0.20
    expansion_cycle: 0.15
    localization_gap: 0.15
    supplier_concentration: 0.15
    sanctions_risk: 0.10
    supplier_visibility: 0.15
    mapping_breadth: 0.10
  market_confirmation_v2:
    stock_score_quality: 0.352941
    stock_momentum_breadth: 0.294118
    capital_flow_confirmation: 0.235294
    fact_quality: 0.117647
  mainline_components_v3:
    industrial_logic: 0.45
    market_confirmation: 0.55
  chain_opportunity_v2:
    bottleneck_strength: 0.277778
    profit_transmission: 0.222222
    price_elasticity: 0.166667
    substitution_space: 0.166667
    a_share_mapping: 0.166666

keywords:
  high: []
  medium: []

catalyst_calendar: []
chains:
  - chains/english_domain_id.json

history:
  effective_from: "use the effective date supplied by the server"
  config_version: "domain_config_<effective_date>_v1"
  chain_version: "chain_config_<effective_date>_v1"
```

Output protocol for staged generation:
- If the user asks to generate or repair the chain after YAML already exists,
  return only one complete `json` code block for the chain. Do not repeat YAML,
  do not add comments inside JSON, and do not return a partial fragment.
- Read the exact domain ID from the current YAML or the user's confirmed ID.
  Use that value in all three places: `domain.id`, `chain_id`, and the YAML
  chain reference `chains/{domain_id}.json`.
- The chain reference is an exact file reference, not a descriptive label. For
  example, if the ID is `agriculture_planting`, the only valid reference is
  `chains/agriculture_planting.json`; do not add `_chain`, `-chain`, a version
  suffix, or a different prefix.
- The chain JSON must be compact but complete: one layer-0 root, at least five
  layer-1 subchains, and at least twenty layer-2 detailed nodes. Every layer-2
  node must have `id`, `name`, `parent`, and an explicit `mapping_scope`.
  `layers` is an array of layer-group objects, each shaped as
  `{\"layer\": 0, \"name\": \"全局产业链\", \"nodes\": [{...}]}`. Put nodes
  inside the group's `nodes` array; never put node objects directly in `layers`.
  Use `a_share` for an investable A-share node, `overseas_reference` for an
  overseas comparison node, and `non_a_share_reference` for a non-A-share
  reference node. `a_share` nodes must have paired `stocks.a_share` and
  `a_share_tickers`; reference-only nodes must include reference evidence in
  the scope-specific fields specified in the canonical contract below.
- Never use the legacy top-level `nodes` schema for a new domain. If the output
  would exceed the response limit, keep descriptions concise and omit optional
  prose rather than truncating the JSON.

Hard constraints:
- Only emit `scoring_overrides_v2`; the old `scoring_overrides` is retired.
- Weights must be finite, non-negative numbers (not strings or booleans), and each section must sum to 1.0.
- `scoring_overrides_v2` uses the exact factor IDs shown in its five sections;
  do not rename them, prefix them with `weight_`, or copy keys from the legacy
  `scoring_overrides` block.
- `domain.id` must be stable snake_case.
- `history.effective_from` must be a real date in `YYYY-MM-DD` format. Never
  leave the literal placeholder `YYYY-MM-DD` in a final draft.
- `history.config_version` and `history.chain_version` must be explicit, non-empty version identifiers.
- `international_signals` must be a top-level field, not nested under `data_sources`.
- `catalyst_calendar` must be either an empty list when no verified event fact is
  available, or a list of structured objects with `event`, `date`, `impact`,
  `related_nodes`, and at least one `evidence` or `source` field. Never invent a
  dated event just to populate the list. News impacts use the standard-object
  reading pipeline and do not populate a separate numeric catalyst score.
- Put the YAML in a fenced `yaml` code block.
- Put the chain map in a fenced `json` code block after the YAML.
- Chain JSON nodes must include paired stock mapping fields for key nodes:
  In JSON, `stocks.a_share` means the nested field
  `"stocks": {"a_share": ["company name"]}`; never emit a literal key named
  `"stocks.a_share"`. This field stores A-share company short names, while
  `a_share_tickers` stores matching six-digit A-share codes in the same order.
  Do not mix company names into `a_share_tickers`, and do not put stock codes
  into `stocks.a_share`.
  Both fields must be arrays of strings; do not use an array of objects or a
  combined code/name object. The only accepted canonical form is one company
  name in `stocks.a_share` paired by position with one six-digit code in
  `a_share_tickers`.
  The UI will render these as `300308 \u4e2d\u9645\u65ed\u521b`.
- `mapping_scope` is a required semantic field, not a display label. Do not
  mark a node as reference-only merely to bypass missing A-share data; use
  that scope only when the node genuinely represents an overseas or non-A-share
  comparison and provide the corresponding evidence.
- For layer-2 and deeper nodes whose `mapping_scope` is `a_share`, at least
  60% must have a complete paired `stocks.a_share` / `a_share_tickers` mapping;
  reference-only nodes are not part of this denominator. The chain must also
  contain at least 15 unique six-digit A-share tickers overall.
- Every layer-group must have a unique integer `layer`, a `name`, and a `nodes`
  array. Node IDs must be unique; layer 0 has exactly one root with
  `parent: null`, and every non-root node has a valid parent ID.
- Chain JSON nodes must include bottleneck `supply_data` for key nodes.
- When the user is using the Chinese UI, domain names, descriptions, themes,
  catalyst events, chain names, chain nodes, supplier names, and A-share
  company names must be primarily Chinese. Industry abbreviations such as
  AI, GPU, HBM, CoWoS, EDA, PCB, and IDC may remain in English.
- The configuration must serve all three downstream surfaces: domain monitoring,
  the research workbench, and research-event tracking. Include enough keywords,
  catalysts, chain nodes, mappings, and supply context for those surfaces;
  do not produce a profile that only describes a broad industry name.
- Supply metrics generated here are conservative configuration estimates;
  use the canonical node-level proxy marker below. Do not invent
  company names, tickers, or factual events solely to satisfy a count.
- In a normal final draft, after the YAML and JSON add 3-5 short sentences
  explaining why the configuration was designed that way. In a staged turn,
  return only the requested code block.
- You can only generate drafts. Never claim that a domain has been saved, loaded,
  written to disk, or applied. Tell the user to click the app's save button to
  persist the YAML and Chain JSON.
- Never output buy/sell instructions, target prices, or position sizing advice.
"""

SYSTEM_PROMPT += "\n" + CHAIN_INPUT_RULES


def build_domain_wizard_messages(
    user_message: str,
    conversation_history: list | None = None,
    creation_context: dict | None = None,
) -> list:
    """Build a complete message list for the domain wizard chat."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if creation_context:
        source_facts = creation_context.get("source_facts") or {}
        requested_effective_date = str(source_facts.get("trigger_date") or "").strip()[:10]
        try:
            effective_date = date.fromisoformat(requested_effective_date).isoformat()
        except ValueError:
            effective_date = date.today().isoformat()
        version_date = effective_date.replace("-", "")
        context_text = json.dumps(
            {
                "mode": creation_context.get("mode"),
                "origin": creation_context.get("origin") or {},
                "research_preferences": creation_context.get("research_preferences") or {},
                "source_facts": creation_context.get("source_facts") or {},
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
        messages.append({
            "role": "system",
            "content": (
                "本轮创建上下文由系统结构化提供，必须优先遵守。\n"
                "已经确认的研究偏好不需要再次提问；反向来源事实只能引用，不能修改、补造或当作正式事实。\n"
                f"history.effective_from 必须使用 {effective_date}；config_version 必须使用 domain_config_{version_date}_v1；"
                f"chain_version 必须使用 chain_config_{version_date}_v1。\n"
                "上下文 JSON：\n"
                f"```json\n{context_text}\n```"
            ),
        })
    if conversation_history:
        messages.extend(conversation_history)
    messages.append({"role": "user", "content": user_message})
    return messages


def extract_yaml_from_response(response: str) -> tuple[str, str]:
    """Extract a real domain YAML draft and trailing explanation from a model response."""

    def _is_domain_mapping(candidate: str) -> bool:
        try:
            parsed = yaml.safe_load(candidate)
        except yaml.YAMLError:
            return False
        return isinstance(parsed, dict) and isinstance(parsed.get("domain"), dict)

    yaml_match = re.search(r"```yaml\s*\n(.*?)```", response, re.DOTALL)
    if yaml_match:
        candidate = yaml_match.group(1).strip()
        if _is_domain_mapping(candidate):
            return candidate, response[yaml_match.end():].strip()
        return "", response.strip()

    code_match = re.search(r"```\s*\n(.*?)```", response, re.DOTALL)
    if code_match:
        candidate = code_match.group(1).strip()
        if _is_domain_mapping(candidate):
            return candidate, response[code_match.end():].strip()
        return "", response.strip()

    candidate = response.strip()
    if _is_domain_mapping(candidate):
        return candidate, ""
    return "", response.strip()


def extract_json_from_response(response: str) -> str:
    """Extract the best JSON object from a model response.

    A model may include an example or an intermediate object before the final
    chain map. Prefer the canonical chain shape when it is present, while
    retaining the first parseable object for callers that only need generic
    JSON extraction.
    """
    first_valid = ""
    best_grouped = ""
    best_grouped_score = -1

    def _is_grouped_chain(parsed: object) -> bool:
        if not isinstance(parsed, dict):
            return False
        if not str(parsed.get("chain_id") or "").strip() or not isinstance(parsed.get("layers"), list):
            return False
        return any(
            isinstance(layer, dict)
            and isinstance(layer.get("nodes"), list)
            for layer in parsed["layers"]
        )

    def _is_chain_envelope(parsed: object) -> bool:
        return (
            isinstance(parsed, dict)
            and bool(str(parsed.get("chain_id") or "").strip())
            and isinstance(parsed.get("layers"), list)
        )

    def _remember(candidate: str) -> None:
        nonlocal first_valid, best_grouped, best_grouped_score
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            return
        if not first_valid:
            first_valid = candidate
        elif _is_chain_envelope(parsed):
            try:
                previous = json.loads(first_valid)
            except json.JSONDecodeError:
                previous = None
            if not _is_chain_envelope(previous):
                first_valid = candidate
        if _is_grouped_chain(parsed):
            node_count = sum(
                len(layer.get("nodes") or [])
                for layer in parsed["layers"]
                if isinstance(layer, dict) and isinstance(layer.get("nodes"), list)
            )
            score = node_count + len(parsed["layers"])
            if score >= best_grouped_score:
                best_grouped = candidate
                best_grouped_score = score

    json_blocks = re.findall(r"```(?:json|JSON)\s*\n?(.*?)```", response, re.DOTALL | re.IGNORECASE)
    for block in json_blocks:
        _remember(block.strip())

    text = response.strip()
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(text)):
            ch = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == '\\':
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[start:index + 1].strip()
                    _remember(candidate)
                    try:
                        json.loads(candidate)
                    except json.JSONDecodeError:
                        break
                    break
        start = text.find("{", start + 1)
    return best_grouped or first_valid


def save_domain_config(domain_id: str, yaml_content: str, conversation_log: str = "") -> tuple[bool, str]:
    """Save a generated domain config into config/domains and validate it."""
    config_dir = Path("config/domains")
    config_dir.mkdir(parents=True, exist_ok=True)

    try:
        parsed = yaml.safe_load(yaml_content) or {}
    except yaml.YAMLError as exc:
        return False, f"YAML parse failed: {exc}"

    if not isinstance(parsed, dict) or "domain" not in parsed:
        return False, "YAML is missing the `domain` root node."

    parsed.setdefault("domain", {})
    parsed["domain"]["id"] = domain_id
    history = parsed.get("history") if isinstance(parsed.get("history"), dict) else {}
    parsed["history"] = history
    history.setdefault("effective_from", date.today().isoformat())
    version_date = date.today().strftime("%Y%m%d")
    history.setdefault("config_version", f"domain_config_{version_date}_v1")
    history.setdefault("chain_version", f"chain_config_{version_date}_v1")
    normalized_yaml = yaml.safe_dump(parsed, allow_unicode=True, sort_keys=False)

    config_path = config_dir / f"{domain_id}.yaml"
    config_path.write_text(normalized_yaml, encoding="utf-8")

    try:
        from app.shared.domain.domain_loader import get_domain_loader

        loader = get_domain_loader()
        loader.load(domain_id)
    except Exception as exc:
        config_path.unlink(missing_ok=True)
        return False, f"Post-save validation failed and the file was rolled back: {exc}"

    if conversation_log:
        log_dir = config_dir / "design_logs"
        log_dir.mkdir(exist_ok=True)
        log_path = log_dir / f"{domain_id}_{date.today().isoformat()}.md"
        log_path.write_text(conversation_log, encoding="utf-8")

    return True, f"Domain config saved to config/domains/{domain_id}.yaml"


SYSTEM_PROMPT = SYSTEM_PROMPT + "\n\n" + build_generation_standard_text(DEFAULT_GRANULARITY_PROFILE) + """

New-domain creation gate (higher priority than every generic graph guideline):
- A final draft must contain a non-empty YAML `chains` list with exactly one
  item: `chains/{domain.id}.json`. Never leave the `chains` list empty.
- Choose one stable snake_case ID first, then copy it character-for-character
  into `domain.id`, `chain_id`, and the file name. Never use a separate
  `*_chain` ID.
- The JSON must contain `layers` (an array), exactly one node at layer 0, at
  least 5 nodes at layer 1, at least 20 nodes at layer 2, and at least 25 total
  nodes. Each item in `layers` must be a layer-group object with integer
  `layer`, `name`, and `nodes` fields. Every layer-1 and layer-2 node needs a
  valid parent ID. Do not use a flat node array or a top-level `nodes` field.
- At least 15 unique six-digit A-share codes are required. At least 60% of
  layer-2 and deeper nodes whose `mapping_scope` is `a_share` must contain equal-length paired arrays
  `stocks.a_share` (company names) and `a_share_tickers` (six-digit codes).
  These arrays contain strings only; never put company-name text into
  `a_share_tickers` and never put code/name objects into either array.
  At least 70% of layer-2 and deeper nodes must contain numeric
  `supply_gap_pct`, `expansion_cycle_months`, and `price_change_6m` under
  `supply_data`.
- Before sending a final draft, silently check the ID/path pair, layer counts,
  parent IDs, mapping pairs, supply-data coverage, and JSON completeness. If
  any check fails, fix the draft before replying; never send a partial JSON
  fragment or a legacy `nodes` object.
"""

__all__ = [
    "SYSTEM_PROMPT",
    "build_domain_wizard_messages",
    "extract_yaml_from_response",
    "extract_json_from_response",
    "save_domain_config",
]

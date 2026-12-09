import json
from pathlib import Path


def _complete_chain_json(chain_id="robotics"):
    subchains = [f"sub_{index}" for index in range(1, 6)]
    layers = [
        {
            "layer": 0,
            "name": "\u5168\u5c40\u4ea7\u4e1a\u94fe",
            "nodes": [{"id": "root", "name": "\u673a\u5668\u4eba\u5168\u4ea7\u4e1a\u94fe", "children": subchains}],
        },
        {
            "layer": 1,
            "name": "\u4e00\u7ea7\u5b50\u4ea7\u4e1a\u94fe",
            "nodes": [
                {
                    "id": subchain_id,
                    "name": f"\u673a\u5668\u4eba\u5b50\u94fe{index}",
                    "parent": "root",
                    "children": [f"{subchain_id}_node_{node_index}" for node_index in range(1, 6)],
                }
                for index, subchain_id in enumerate(subchains, start=1)
            ],
        },
        {"layer": 2, "name": "\u7ec6\u5206\u73af\u8282", "nodes": []},
    ]
    ticker = 300001
    for subchain_id in subchains:
        for node_index in range(1, 6):
            code = str(ticker).zfill(6)
            layers[2]["nodes"].append(
                {
                    "id": f"{subchain_id}_node_{node_index}",
                    "name": f"\u673a\u5668\u4eba\u7ec6\u5206\u73af\u8282{ticker}",
                    "parent": subchain_id,
                    "stocks": {"a_share": [f"Company {code}"], "a_share_tickers": [code]},
                    "a_share_tickers": [code],
                    "mapping_scope": "a_share",
                    "supply_data": {
                        "supply_gap_pct": 10,
                        "expansion_cycle_months": 12,
                        "price_change_6m": 5,
                    },
                }
            )
            ticker += 1
    return json.dumps({"chain_id": chain_id, "chain_name": "\u673a\u5668\u4eba\u4ea7\u4e1a\u94fe", "layers": layers})


def test_domain_wizard_creates_global_graph_and_subchains(tmp_path):
    from core.domain.domain_wizard import DomainWizard

    wizard = DomainWizard()
    wizard.config_dir = tmp_path / "domains"
    wizard.chains_dir = tmp_path / "chains"
    wizard.graphs_dir = tmp_path / "graphs"
    wizard.logs_dir = wizard.config_dir / "design_logs"
    wizard.config_dir.mkdir(parents=True, exist_ok=True)
    wizard.chains_dir.mkdir(parents=True, exist_ok=True)
    wizard.graphs_dir.mkdir(parents=True, exist_ok=True)
    wizard.logs_dir.mkdir(parents=True, exist_ok=True)

    generated = {
        "domain_yaml": """
domain:
  id: wrong_id
  name: "\u673a\u5668\u4eba\u9886\u57df"
  description: "\u7528\u4e8e\u9a8c\u8bc1\u56fe\u8c31\u4ea7\u7269\u7684\u6d4b\u8bd5\u9886\u57df"
  icon: robot
keywords:
  high:
    - robot
    - controller
  medium:
    - power
chains:
  - chains/wrong_id.json
""".strip(),
        "chain_json": _complete_chain_json("wrong_id"),
        "international_mapping": "",
        "explanation": "配置说明",
    }

    results = wizard.create_domain_files(generated, "robotics")

    manifest_path = Path(results["graph_manifest"])
    global_graph_path = Path(results["global_graph"])
    subchains_path = Path(results["subchains"])

    assert manifest_path.exists()
    assert global_graph_path.exists()
    assert subchains_path.exists()

    global_graph = json.loads(global_graph_path.read_text(encoding="utf-8"))
    subchains = json.loads(subchains_path.read_text(encoding="utf-8"))

    assert global_graph["domain_id"] == "robotics"
    assert global_graph["scope"] == "global"
    assert len(global_graph["nodes"]) >= 4
    assert len(subchains["items"]) >= 2

    first_ids = [item["subchain_id"] for item in subchains["items"]]

    rerun = wizard.create_domain_files(generated, "robotics")
    subchains_rerun = json.loads(Path(rerun["subchains"]).read_text(encoding="utf-8"))
    second_ids = [item["subchain_id"] for item in subchains_rerun["items"]]

    assert first_ids == second_ids


def test_domain_graph_tickers_are_codes_and_names_live_in_metadata():
    from core.graph.domain_graph_generator import build_domain_global_graph

    chain = {
        "chain_id": "demo",
        "chain_name": "\u6d4b\u8bd5\u4ea7\u4e1a\u94fe",
        "layers": [
            {"name": "\u6839\u8282\u70b9", "nodes": [{"id": "root", "name": "\u6839", "children": ["optical"]}]},
            {
                "name": "\u5173\u952e\u73af\u8282",
                "nodes": [
                    {
                        "id": "optical",
                        "name": "\u5149\u6a21\u5757",
                        "parent": "root",
                        "stocks": {"a_share": ["\u4e2d\u9645\u65ed\u521b"]},
                        "a_share_tickers": ["300308"],
                    }
                ],
            },
        ],
    }

    graph, _subchains = build_domain_global_graph("demo", chain)
    mapped = next(node for node in graph.nodes if node.label == "\u5149\u6a21\u5757")

    assert mapped.tickers == ["300308"]
    assert mapped.metadata["a_share_records"] == [
        {"stock_code": "300308", "stock_name": "\u4e2d\u9645\u65ed\u521b", "source": "stocks.a_share"}
    ]


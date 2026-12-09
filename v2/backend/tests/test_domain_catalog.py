from app.domains.catalog import flatten_chain_nodes


def test_flatten_chain_nodes_aggregates_mapped_leaf_facts_to_intermediate_node():
    chain = {
        "layers": [
            {
                "layer": 2,
                "nodes": [
                    {
                        "id": "parent",
                        "name": "Parent",
                        "children": ["leaf_a", "leaf_b"],
                    }
                ],
            },
            {
                "layer": 3,
                "nodes": [
                    {
                        "id": "leaf_a",
                        "name": "Leaf A",
                        "parent": "parent",
                        "a_share_tickers": ["000001", "000002"],
                        "stocks": {"a_share": ["A", "B"]},
                        "supply_data": {
                            "supply_gap_pct": 10,
                            "supplier_concentration": "medium",
                        },
                    },
                    {
                        "id": "leaf_b",
                        "name": "Leaf B",
                        "parent": "parent",
                        "a_share_tickers": ["000002", "000003"],
                        "stocks": {"a_share": ["B", "C"]},
                        "supply_data": {
                            "supply_gap_pct": 20,
                            "supplier_concentration": "high",
                        },
                    },
                ],
            },
        ]
    }

    rows = {row["node_id"]: row for row in flatten_chain_nodes(chain)}
    parent = rows["parent"]

    assert parent["a_share_tickers"] == ["000001", "000002", "000003"]
    assert parent["a_share_names"] == ["A", "B", "C"]
    assert parent["mapping_source"] == "descendant_union"
    assert parent["supply_data_source"] == "descendant_aggregate"
    assert parent["supply_data"]["supply_gap_pct"] == 15
    assert parent["supply_data"]["supplier_concentration"] == "medium"


def test_flatten_chain_nodes_rebuilds_children_from_parent_and_normalizes_level():
    chain = {
        "chain_id": "demo_chain",
        "layers": [
            {"level": 0, "nodes": [{"id": "root", "name": "全局"}]},
            {"level": 1, "nodes": [{"id": "sub", "name": "子链", "parent": "root"}]},
            {"level": 2, "nodes": [{"id": "leaf", "name": "细分", "parent": "sub"}]},
        ],
    }

    rows = {row["node_id"]: row for row in flatten_chain_nodes(chain)}

    assert rows["root"]["layer"] == 0
    assert rows["root"]["layer_name"] == "全局产业链"
    assert rows["root"]["children"] == ["sub"]
    assert rows["sub"]["children"] == ["leaf"]
    assert rows["leaf"]["children"] == []

"""
Chain JSON enrichment: maps key_suppliers company names to A-share stock codes.
Reads all chain JSONs, adds `a_share_tickers` to each node.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# ── Comprehensive A-share company name → ticker mapping ──
# Verified against known market data for AI hardware / semiconductor supply chains
NAME_TO_TICKER = {
    # ── AI Server / Assembly ──
    "工业富联": "601138",
    "浪潮信息": "000977",
    "浪潮": "000977",
    "紫光股份": "000938",
    "拓维信息": "002261",
    "中科曙光": "603019",
    "弘信电子": "300657",
    "中兴通讯": "000063",

    # ── Optical Modules / CPO ──
    "中际旭创": "300308",
    "新易盛": "300502",
    "光迅科技": "002281",
    "华工科技": "000988",
    "天孚通信": "300394",
    "联特科技": "301205",
    "德科立": "688205",
    "剑桥科技": "603083",
    "博创科技": "300548",
    "太辰光": "300570",
    "腾景科技": "688195",

    # ── Silicon Photonics / Optical Chips ──
    "仕佳光子": "688313",
    "源杰科技": "688498",
    "长光华芯": "688048",
    "光库科技": "300620",

    # ── Optical Engine / Switch ──
    "锐捷网络": "301165",
    "菲菱科思": "301191",
    "盛科通信": "688702",

    # ── PCB / Substrate ──
    "沪电股份": "002463",
    "胜宏科技": "300476",
    "深南电路": "002916",
    "鹏鼎控股": "002938",
    "景旺电子": "603228",
    "兴森科技": "002436",
    "崇达技术": "002815",
    "生益科技": "600183",

    # ── Cooling ──
    "英维克": "002837",
    "高澜股份": "300499",
    "同飞股份": "300990",
    "佳力图": "603912",
    "申菱环境": "301018",
    "依米康": "300249",

    # ── Power Supply / HVDC / UPS ──
    "禾望电气": "603063",
    "欧陆通": "300870",
    "中恒电气": "002364",
    "科华数据": "002335",
    "科士达": "002518",
    "麦格米特": "002851",
    "伊戈尔": "002922",
    "盛弘股份": "300693",
    "动力源": "600405",
    "良信股份": "002706",
    "正泰电器": "601877",

    # ── Transformer ──
    "金盘科技": "688676",
    "明阳电气": "301291",
    "特锐德": "300001",
    "思源电气": "002028",
    "中国西电": "601179",
    "四方股份": "601126",

    # ── Diesel Generator / BBU ──
    "潍柴重机": "000880",
    "科泰电源": "300153",
    "泰豪科技": "600590",
    "蔚蓝锂芯": "002245",
    "亿纬锂能": "300014",
    "鹏辉能源": "300438",

    # ── Passive Components ──
    "风华高科": "000636",
    "三环集团": "300408",
    "顺络电子": "002138",
    "艾华集团": "603989",
    "江海股份": "002484",

    # ── Semiconductor Materials ──
    "华特气体": "688268",
    "金宏气体": "688106",
    "凯美特气": "002549",
    "南大光电": "300346",
    "晶瑞电材": "300655",
    "上海新阳": "300236",
    "江丰电子": "300666",
    "阿石创": "300706",
    "有研新材": "600206",
    "江化微": "603078",
    "安集科技": "688019",
    "鼎龙股份": "300054",
    "中芯国际": "688981",

    # ── Advanced Packaging ──
    "长电科技": "600584",
    "通富微电": "002156",
    "华天科技": "002185",
    "晶方科技": "603005",
    "甬矽电子": "688362",

    # ── Power Semiconductors ──
    "时代电气": "688187",
    "斯达半导": "603290",
    "士兰微": "600460",
    "宏微科技": "688711",

    # ── Tungsten / Molybdenum ──
    "厦门钨业": "600549",
    "洛阳钼业": "603993",
    "中钨高新": "000657",
    "章源钨业": "002378",
    "金钼股份": "601958",

    # ── Server OEM ──
    "中际旭创": "300308",
    "曙光数创": "872808",

    # ── SST / New tech ──
    "四方股份": "601126",
    "中国西电": "601179",
    "思源电气": "002028",

    # ── Other ──
    "萤石网络": "688475",
    "海康威视": "002415",
}


def enrich_chain(chain_path: Path) -> dict:
    """Read a chain JSON, add a_share_tickers to each node, return enriched data."""
    with open(chain_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    nodes_added = 0
    tickers_added = 0

    def process_nodes(nodes_list):
        nonlocal nodes_added, tickers_added
        for node in nodes_list:
            suppliers = node.get("key_suppliers", [])
            if not suppliers:
                continue
            tickers = []
            for name in suppliers:
                # Strip parenthetical notes like "(海外)", "(美)", etc.
                clean = name.split("(")[0].strip()
                if clean in NAME_TO_TICKER:
                    tickers.append(NAME_TO_TICKER[clean])
            if tickers:
                # Deduplicate
                tickers = list(dict.fromkeys(tickers))
                node["a_share_tickers"] = tickers
                nodes_added += 1
                tickers_added += len(tickers)

    for layer in data.get("layers", []):
        process_nodes(layer.get("nodes", []))

    return data, nodes_added, tickers_added


def main():
    chains_dir = Path("config/chains")
    if not chains_dir.exists():
        chains_dir = Path(__file__).resolve().parent.parent / "config/chains"

    print(f"Enriching chains in {chains_dir}")
    total_nodes = 0
    total_tickers = 0

    for chain_file in sorted(chains_dir.glob("*.json")):
        enriched, nodes, tickers = enrich_chain(chain_file)
        # Write back
        with open(chain_file, "w", encoding="utf-8") as f:
            json.dump(enriched, f, ensure_ascii=False, indent=2)
        total_nodes += nodes
        total_tickers += tickers
        print(f"  {chain_file.name}: {nodes} nodes enriched, {tickers} tickers added")

    print(f"\nTotal: {total_nodes} nodes enriched, {total_tickers} ticker references added")


if __name__ == "__main__":
    main()

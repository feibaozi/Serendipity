"""Start the shared chart server for the personal Obsidian vault."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from .live_chart import serve


def main():
    project = Path(__file__).resolve().parents[2]
    database = Path("D:/数据/SerendipityDATAbase/qdc_market.sqlite")
    library = project / "v2/frontend/node_modules/echarts/dist/echarts.min.js"
    archive = Path("D:/个人知识库/分区/Serendipity/来源/动态图版本")
    vault = Path("D:/个人知识库")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isolation-root", type=Path, help="验收包目录（含 vault）")
    parser.add_argument("--replay", action="store_true", help="读取隔离包内的 QDC 回放副本")
    args = parser.parse_args()
    qdc = Path("D:/数据/QDCData")
    port = 8874
    if args.isolation_root:
        root = args.isolation_root.resolve()
        if not root.is_relative_to(project / "v2/docs/audits") or not (root/"vault/vault.json").is_file():
            parser.error("需要 audits 内已登记的隔离库")
        archive = root / "vault/分区/Serendipity/来源/动态图版本"
        vault = root / "vault"
        port = 8896
        if args.replay:
            qdc = root / "replay-qdc"
    elif args.replay:
        parser.error("--replay 需要隔离库")
    for path in (database, library):
        if not path.is_file():
            raise SystemExit(f"找不到文件：{path}")
    if not archive.is_dir():
        raise SystemExit(f"找不到归档目录：{archive}")
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.execute("PRAGMA query_only=ON")
        if not connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='dataset_publication'"
        ).fetchone():
            raise SystemExit("图表要求 QDC 市场库")
    print(f"QDC 市场库（只读）：{database}")
    print("正在启动知识库图表。请保留本窗口，关闭窗口即可停止服务。", flush=True)
    try:
        serve(database, archive, library, port, "qdc", qdc, project_vault=vault)
    except OSError as error:
        if getattr(error, "winerror", None) == 10048:
            raise SystemExit(f"图表端口 {port} 已被占用，请检查已打开的服务窗口。")
        raise
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

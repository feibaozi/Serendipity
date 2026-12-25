"""Manual GitHub star discovery and durable handoff for an isolated vault."""
import argparse
from datetime import datetime, timezone
import json
from .naming import is_repository_page
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .delivery import atomic_json, safe_path
from .locking import zone_lock
from .open_source_import import ENTRY, MANIFEST, ZONE, repository

STATE = f"{ENTRY}/GitHub 星标待办.json"
PROJECT = Path(__file__).resolve().parents[2]


def fetch(account):
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,39}", account):
        raise ValueError("invalid_github_login")
    found = {}
    page = 1
    while True:
        query = urlencode({"per_page": 100, "page": page, "sort": "created", "direction": "desc"})
        request = Request(f"https://api.github.com/users/{account}/starred?{query}", headers={
            "Accept": "application/vnd.github.star+json", "User-Agent": "obsidian-stars-discovery",
        })
        with urlopen(request, timeout=25) as response:
            records = json.load(response)
            more = 'rel="next"' in response.headers.get("Link", "")
        if not isinstance(records, list) or more and not records:
            raise ValueError("invalid_github_page")
        for record in records:
            repo = record["repo"]
            identity = repository(repo["html_url"])
            key = str(repo["id"])
            if not identity or key in found or identity != repo["full_name"].casefold():
                raise ValueError("unstable_or_invalid_github_snapshot")
            found[key] = {"repo": identity, "starred_at": record["starred_at"]}
        if not more:
            return found
        page += 1


def isolated(root):
    root = root.absolute()
    if any(part.casefold() == "private" for part in root.parts):
        raise ValueError("private_path_forbidden")
    resolved = root.resolve()
    if not resolved.is_relative_to(PROJECT / "_tmp") or resolved == PROJECT / "_tmp":
        raise ValueError("isolation_root_required")
    return root


def discover(root, account, read_stars=fetch):
    root = isolated(root)
    with zone_lock(root, "open-source-stars"):
        path = safe_path(root, STATE)
        state = json.loads(path.read_bytes()) if path.exists() else {
            "account": account.casefold(), "stars": {}, "queue": {},
        }
        if state["account"] != account.casefold():
            raise ValueError("github_account_changed")
        projects = json.loads(safe_path(root, MANIFEST).read_bytes())["projects"]
        latest = read_stars(account)
        added = latest.keys() - state["stars"].keys()
        for key, star in latest.items():
            if key in added and key not in state["queue"]:
                state["queue"][key] = {**star, "status": "existing" if star["repo"] in projects else "pending"}
        removed = state["stars"].keys() - latest.keys()
        if state["stars"] != latest or not path.exists():
            state["stars"] = latest
            state["observed_at"] = datetime.now(timezone.utc).isoformat()
            atomic_json(path, state)
        return {"stars": len(latest), "added": len(added), "removed": len(removed),
                "matched": sum(star["repo"] in projects for star in latest.values()),
                "pending": sum(item["status"] == "pending" for item in state["queue"].values())}


def finish(root, key, receipt):
    root = isolated(root)
    if (not receipt.startswith(f"{ZONE}/维护记录/") or not receipt.endswith(".md")
            or any(part.casefold() == "private" for part in Path(receipt).parts)):
        raise ValueError("invalid_receipt_path")
    with zone_lock(root, "open-source-stars"):
        path = safe_path(root, STATE)
        state = json.loads(path.read_bytes())
        item = state["queue"][key]
        if item["status"] == "done":
            return
        if item["status"] != "pending":
            raise ValueError("item_not_pending")
        manifest = json.loads(safe_path(root, MANIFEST).read_bytes())
        page = manifest["projects"][item["repo"]]
        if not is_repository_page(ZONE, item['repo'], page):
            raise ValueError("invalid_project_path")
        if not safe_path(root, page).is_file() or not safe_path(root, receipt).is_file():
            raise ValueError("verified_artifacts_required")
        item.update(status="done", receipt=receipt)
        atomic_json(path, state)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, required=True)
    command = parser.add_subparsers(dest="command", required=True)
    command.add_parser("discover").add_argument("account")
    done = command.add_parser("finish")
    done.add_argument("key")
    done.add_argument("receipt")
    args = parser.parse_args()
    if args.command == "discover":
        print(json.dumps(discover(args.vault, args.account), ensure_ascii=False))
    else:
        finish(args.vault, args.key, args.receipt)

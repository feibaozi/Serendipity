"""Manual clipping pilot. Only the isolated project vault can receive files."""
from hashlib import sha256
import json
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit

import yaml

from .open_source_overview import PROJECT, ZONE, OVERVIEW, write, wiki, read_optional
from .personal_clips import read_clip, finished_bytes
from .delivery import safe_path, atomic_json
from .locking import zone_lock

ROOT = PROJECT / "_tmp/unified-clips/vault"
INBOX = "入口区/手动收件"
INDEX = "state/unified-clips.json"
WATCH = f"{ZONE}/长期页/前端制作类项目.md"
START = "<!-- website-list:start -->"
END = "<!-- website-list:end -->"


def identify(url):
    u = urlsplit(url)
    args = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
            if not k.lower().startswith("utm_")]
    return urlunsplit((u.scheme, u.netloc, u.path or "/", urlencode(args), ""))


def route(reason, body):
    if any(s in reason for s in ("只看排版", "灵感收藏", "留作文章")):
        return "个人收藏"
    if "Tailwind CSS" in body and "component library" in body.lower() and "HTML" in body:
        return "开源项目与工具"
    if "文章" in reason or len(body.split()) > 150 and body.count(". ") >= 10 and "component library" not in body.lower():
        return "个人收藏"
    return "待分类"


def update_list(path, entries):
    text = read_optional(ROOT, path).decode()
    if START in text or END in text:
        if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
            raise ValueError("manual_conflict")
        prefix, _, rest = text.partition(START)
        suffix = rest.partition(END)[2]
    else:
        prefix, suffix = text + "\n\n", "\n"
    lines = [START, "## 独立网站 · " + str(len(entries)) + " 项", ""]
    for entry in entries:
        lines.append("- " + wiki(entry["page"], entry["title"]) + " · " + entry["summary"])
    write(ROOT, path, (prefix + "\n".join([*lines, END]) + suffix).encode())


def process():
    with zone_lock(ROOT, "manual-clips"):
        receipts = []
        folder = safe_path(ROOT, INBOX)
        for file in sorted(folder.glob("*.md")):
            current = safe_path(ROOT, INBOX + "/" + file.name)
            raw = finished_bytes(current)
            title, url, body, attachments = read_clip(raw)
            if attachments:
                receipts.append("待配对")
                continue
            meta = yaml.safe_load(raw.decode("utf-8-sig").replace("\r\n", "\n").split("---\n", 2)[1])
            reason = str(meta.get("收藏理由") or "").strip()
            domain = route(reason, body)
            if domain == "待分类":
                receipts.append(domain)
                continue
            key = sha256(identify(url).encode()).hexdigest()
            target = f"分区/{domain}/来源/网页/{key}/{sha256(raw).hexdigest()}.md"
            if read_optional(ROOT, target) is None:
                write(ROOT, target, raw)
            if read_optional(ROOT, target) != raw: raise ValueError("archive_conflict")
            index = json.loads(read_optional(ROOT, INDEX) or b"{}")
            item = index.setdefault(key, {"url": url, "versions": []})
            repeated = target in item["versions"]
            if not repeated:
                item["versions"].append(target)
            if domain == "开源项目与工具":
                page = f"{ZONE}/项目档案/web/{key}.md"
                if "page" not in item:
                    item.update(page=page, title=urlsplit(url).hostname,
                                summary="Tailwind CSS 组件与 HTML 页面素材，商用条款待核")
                if read_optional(ROOT, page) is None:
                    write(ROOT, page, ('---\nproject_domain: 前端与 UI 组件\nproject_type: 网站\n'
                        'primary_function: 组件分发\n---\n# ' + item["title"] + "\n\n" + item["summary"]
                        + "\n\n" + url + "\n\n" + wiki(target, "固定网页原件")).encode())
                sites = [v for v in index.values() if "page" in v]
                for name in (OVERVIEW, WATCH):
                    update_list(name, sites)
            if not repeated:
                card = "分区/个人收藏/网页/" + key + ".md" if domain == "个人收藏" else page
                old = read_optional(ROOT, card) or ("# " + urlsplit(url).hostname + "\n").encode()
                link = wiki(target, "归档原件")
                if link.encode() not in old:
                    write(ROOT, card, old + ("\n- " + link + " · " + json.dumps(reason or "未填写", ensure_ascii=False) + "\n").encode())
            atomic_json(safe_path(ROOT, INDEX), index)
            if current.read_bytes() == raw:
                current.unlink()
            receipts.append([domain, repeated, bool(reason)])
        return receipts


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--desktop-pilot", action="store_true")
    if parser.parse_args().desktop_pilot:
        ROOT = ROOT.parent / "统一收件剪藏隔离验收"
    print(process())



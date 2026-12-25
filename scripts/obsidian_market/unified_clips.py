"""Manual evidence-backed clipping, staged for reviewed publication."""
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


QUEUE = "入口区/待补读.md"


def review_key(raw):
    return sha256(raw).hexdigest()


def analyze(raw, review):
    """Validate an agent decision. Content quality is checked by the reader."""
    title, url, body, attachments = read_clip(raw)
    if attachments:
        return "待配对", ""
    if not review or review.get("source") != url or review.get("status") != "已核读":
        return "待补读", ""
    domain = review["domain"]
    if domain not in ("个人收藏", "开源项目与工具"):
        raise ValueError("invalid_zone")
    note = review["analysis"].strip()
    if (not note or url not in note or not review.get("scope") or not review.get("kind")
            or not review.get("date") or not review.get("evidence")
            or any(not ref.startswith("https://") or ref not in note for ref in review["evidence"])):
        raise ValueError("incomplete_review")
    if domain == "开源项目与工具" and not review.get("summary"):
        raise ValueError("missing_summary")
    return domain, note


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


def process(reviews=None):
    with zone_lock(ROOT, "manual-clips"):
        receipts = []
        folder = safe_path(ROOT, INBOX)
        pending = []
        for file in sorted(folder.glob("*.md")):
            current = safe_path(ROOT, INBOX + "/" + file.name)
            raw = finished_bytes(current)
            title, url, body, attachments = read_clip(raw)
            if attachments:
                pending.append((file.name, "待配对"))
                receipts.append("待配对")
                continue
            meta = yaml.safe_load(raw.decode("utf-8-sig").replace("\r\n", "\n").split("---\n", 2)[1])
            reason = str(meta.get("收藏理由") or "").strip()
            review = (reviews or {}).get(review_key(raw))
            domain, note = analyze(raw, review)
            if domain in ("待补读", "待配对"):
                pending.append((file.name, (review or {}).get("gap") or domain))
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
            if item["versions"] and any(not v.startswith(f"分区/{domain}/") for v in item["versions"]):
                raise ValueError("review_existing_domain")
            if domain == "开源项目与工具":
                page = f"{ZONE}/项目档案/web/{key}.md"
                if "page" not in item:
                    item.update(page=page, title=urlsplit(url).hostname,
                                summary=review["summary"])
                if read_optional(ROOT, page) is None:
                    write(ROOT, page, ('---\nproject_domain: 待核\nproject_type: 网站\n'
                        'primary_function: 待核\n---\n# ' + item["title"] + "\n\n" + item["summary"]
                        + "\n\n" + url + "\n\n" + wiki(target, "固定网页原件")).encode())
                item["summary"] = review["summary"]
                sites = [v for v in index.values() if "page" in v]
                item["frontend"] = bool(review.get("frontend"))
                update_list(OVERVIEW, sites)
                if item["frontend"] or START.encode() in (read_optional(ROOT, WATCH) or b""):
                    update_list(WATCH, [v for v in sites if v.get("frontend", False)])
            if not repeated:
                card = "分区/个人收藏/网页/" + key + ".md" if domain == "个人收藏" else page
                old = read_optional(ROOT, card) or ("# " + urlsplit(url).hostname + "\n").encode()
                link = wiki(target, "归档原件")
                if link.encode() not in old:
                    write(ROOT, card, old + ("\n- " + link + " · " + json.dumps(reason or "未填写", ensure_ascii=False) + "\n").encode())
            card = "分区/个人收藏/网页/" + key + ".md" if domain == "个人收藏" else page
            marker = "<!-- reading:" + review_key(raw) + " -->"
            current_card = read_optional(ROOT, card).decode()
            if marker not in current_card:
                write(ROOT, card, (current_card + "\n\n" + marker + "\n" + note + "\n").encode())
            atomic_json(safe_path(ROOT, INDEX), index)
            if current.read_bytes() == raw:
                current.unlink()
            receipts.append([domain, repeated, bool(reason)])
        queue = ["# 待补读", "", "本次手动收件仍需处理的文件", ""]
        queue.extend("- " + wiki(INBOX + "/" + name, name) + " · " + str(gap)
                     for name, gap in pending)
        write(ROOT, QUEUE, ("\n".join(queue) + "\n").encode())
        return receipts


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--desktop-pilot", action="store_true")
    parser.add_argument("--reviews", type=type(ROOT))
    args = parser.parse_args()
    if args.desktop_pilot:
        ROOT = ROOT.parent / "统一收件剪藏隔离验收"
    decisions = {}
    if args.reviews:
        relative = args.reviews.absolute().relative_to(PROJECT / "_tmp")
        if any(part.casefold() == "private" for part in relative.parts):
            raise ValueError("forbidden_path")
        decisions = json.loads(safe_path(PROJECT / "_tmp", relative.as_posix()).read_bytes())
    print(process(decisions))



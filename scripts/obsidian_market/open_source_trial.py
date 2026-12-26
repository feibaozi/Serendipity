"""One approved four-file Obsidian trial. No recurring or general formal writer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from .delivery import atomic_json, check_write, restrict_writes, safe_path
from .locking import zone_lock
from .open_source_import import CATALOG, ENTRY, MANIFEST, ZONE, import_inputs, put_once

PROJECT = Path(__file__).resolve().parents[2]
FORMAL = Path("D:/个人知识库")
SOURCE = Path("C:/Users/hexi/Desktop/进步！！！！/开源项目与工具库")
CONTROL = PROJECT / "_tmp/open-source-formal-trial"
SKILL = "skills/open-source-library-import/SKILL.md"
SAMPLES = (
    CATALOG,
    "星标项目介绍/01-qlib-微软AI量化平台.md",
    "星标项目介绍/html/01-qlib-微软AI量化平台.html",
    "01-研报与深度研究_参考项目详解.md",
)
ARCHIVES = tuple(f"{ZONE}/来源/导入原件/{name}" for name in SAMPLES)
BATCH = f"{ENTRY}/第0001批.md"
PAGE = f"{ZONE}/项目档案/量化研究与策略回测/Qlib｜微软开源的 AI 量化投资平台.md"
README = f"{ZONE}/README.md"
NAVIGATION = ("首页.md", "README.md")
LOCK = "state/locks/open-source.lock"
OUTPUTS = (*ARCHIVES, PAGE, MANIFEST, README, f"{ZONE}/{SKILL}", BATCH, *NAVIGATION)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_optional(root, relative):
    path = safe_path(root, relative)
    return path.read_bytes() if path.exists() else None


def fingerprint(data):
    return sha(data) if data is not None else None


def append_navigation(data):
    if data is None or "开源项目与工具" in data.decode("utf-8-sig"):
        raise ValueError("navigation_missing_or_already_registered")
    newline = "\r\n" if b"\r\n" in data else "\n"
    lines = [
        "", "", "## 开源项目与工具", "",
        "- [[分区/开源项目与工具/README|开源项目与工具分区]]",
        "- [[入口区/开源项目与工具/第0001批|开源项目首批资料]]", "",
    ]
    return data + newline.join(lines).encode()


def prepare(root, control, source):
    stage = control / "bundle"
    sources = {name: safe_path(source, name).read_bytes() for name in SAMPLES}
    baseline = {name: read_optional(root, name) for name in OUTPUTS}
    occupied = [name for name, data in baseline.items() if data is not None and name not in NAVIGATION]
    if occupied:
        raise ValueError(f"formal_path_already_exists: {occupied}")
    result = import_inputs(stage, source, inputs=sources)
    if result != {"events": 4, "files": 4, "projects": 1}:
        raise ValueError("unexpected_trial_contents")
    for name in NAVIGATION:
        put_once(safe_path(stage, name), append_navigation(baseline[name]))
        if safe_path(stage, name).read_bytes() != append_navigation(baseline[name]):
            raise ValueError("navigation_stage_conflict")
    put_once(safe_path(stage, README), (
        "# 开源项目与工具\n\n"
        "本区整理 GitHub 项目、工具与专题。固定原件保存在本区来源目录。\n\n"
        "- [[入口区/开源项目与工具/第0001批|首批资料与原件]]\n"
        f"- [[{PAGE.removesuffix('.md')}|Qlib｜微软开源的 AI 量化投资平台]]\n"
        "- [[分区/开源项目与工具/skills/open-source-library-import/SKILL|维护 skill]]\n\n"
        "由 Codex 手动接手资料判断。首批许可为一次性，后续批次需另行批准。\n"
    ).encode())
    skill = PROJECT / "v2/docs/releases/open-source-library-candidate" / SKILL
    put_once(safe_path(stage, f"{ZONE}/{SKILL}"), skill.read_bytes())
    after = {name: sha(safe_path(stage, name).read_bytes()) for name in OUTPUTS}
    if any(after[archive] != sha(sources[name]) for archive, name in zip(ARCHIVES, SAMPLES)):
        raise ValueError("staged_source_changed")
    return {"phase": "open", "root": str(root), "source": str(source),
            "inputs": {name: sha(data) for name, data in sources.items()},
            "before": {name: fingerprint(data) for name, data in baseline.items()}, "after": after}


def replace_navigation(path, data):
    check_write(path)
    temp = path.with_name(f".open-source-{uuid4().hex}.part")
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def publish(root, control, source, grant, *, interrupt_after=None):
    if (grant["root"] != str(root) or grant["source"] != str(source)
            or set(grant["inputs"]) != set(SAMPLES)
            or set(grant["before"]) != set(OUTPUTS) or set(grant["after"]) != set(OUTPUTS)):
        raise ValueError("permit_scope_changed")
    for name in SAMPLES:
        if sha(safe_path(source, name).read_bytes()) != grant["inputs"][name]:
            raise ValueError("approved_input_changed")
    data = {name: safe_path(control / "bundle", name).read_bytes() for name in OUTPUTS}
    if any(sha(data[name]) != grant["after"][name] for name in OUTPUTS):
        raise ValueError("approved_bundle_changed")
    with restrict_writes(root, (*OUTPUTS, LOCK)), zone_lock(root, "open-source"):
        for name in OUTPUTS:
            current = fingerprint(read_optional(root, name))
            if current not in (grant["before"][name], grant["after"][name]):
                raise ValueError(f"vault_conflict: {name}")
        for index, name in enumerate(OUTPUTS, 1):
            path = safe_path(root, name)
            current = fingerprint(read_optional(root, name))
            if current != grant["after"][name]:
                if current != grant["before"][name]:
                    raise ValueError(f"vault_conflict: {name}")
                if name in NAVIGATION:
                    replace_navigation(path, data[name])
                else:
                    put_once(path, data[name])
            if fingerprint(read_optional(root, name)) != grant["after"][name]:
                raise ValueError(f"verify_failed: {name}")
            if index == interrupt_after:
                raise InterruptedError("isolated test interruption")


def seal_markdown(root, control, grant):
    """Restore only Obsidian's newline conversion, then protect the approved originals."""
    if grant.get("markdown_sealed") or grant["root"] != str(root):
        raise ValueError("markdown_seal_already_used_or_wrong_root")
    names = tuple(name for name in ARCHIVES if name.endswith(".md"))
    originals = {name: safe_path(control / "bundle", name).read_bytes() for name in names}
    with restrict_writes(root, (*names, LOCK)), zone_lock(root, "open-source"):
        for name, original in originals.items():
            if sha(original) != grant["after"][name]:
                raise ValueError("approved_bundle_changed")
            current = read_optional(root, name)
            if current not in (original, original.replace(b"\r\n", b"\n")):
                raise ValueError(f"archive_content_conflict: {name}")
        for name, original in originals.items():
            path = safe_path(root, name)
            if path.read_bytes() != original:
                replace_navigation(path, original)
            check_write(path)
            path.chmod(stat.S_IREAD)
    grant["markdown_sealed"] = True


def execute(action, root, control, source, *, interrupt_after=None):
    with zone_lock(control, "permit"):
        path = safe_path(control, "permit.json")
        grant = json.loads(path.read_bytes()) if path.exists() else None
        if action == "verify":
            if not grant or grant["root"] != str(root):
                raise ValueError("permit_missing_or_wrong_root")
            matches = sum(fingerprint(read_optional(root, name)) == grant["after"][name] for name in OUTPUTS)
            return {"phase": grant["phase"], "matches": matches, "expected": len(OUTPUTS)}
        if action == "seal-markdown":
            if not grant or grant["phase"] != "closed":
                raise ValueError("closed_permit_required")
            seal_markdown(root, control, grant)
        elif action == "open":
            if grant is not None:
                raise ValueError("permit_already_issued")
            grant = prepare(root, control, source)
        else:
            if not grant or grant["phase"] != "open":
                raise ValueError("permit_missing_or_closed")
            if action == "commit":
                publish(root, control, source, grant, interrupt_after=interrupt_after)
            elif action != "close":
                raise ValueError("unknown_action")
            grant["phase"] = "closed"
        atomic_json(path, grant)
        return {"phase": grant["phase"], "files": list(OUTPUTS)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("open", "commit", "close", "verify", "seal-markdown"))
    args = parser.parse_args()
    print(json.dumps(execute(args.action, FORMAL, CONTROL, SOURCE), ensure_ascii=False))

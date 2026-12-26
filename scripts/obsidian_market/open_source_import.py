"""Manual open-source notes import. The CLI accepts only a repository sandbox."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import quote
from uuid import uuid4

from .delivery import _reparse, atomic_json, check_write, restrict_writes, safe_path
from .locking import zone_lock
from .naming import named_document, project_title, project_page, project_family


ZONE = "分区/开源项目与工具"
ENTRY = "入口区/开源项目与工具"
MANIFEST = f"{ZONE}/维护记录/导入清单.json"
CATALOG = "星标项目介绍/projects.json"
SUFFIXES = {".md", ".html", ".json"}
REPO = r"https?://github\.com/([\w.-]+/[\w.-]+)"


def scan(source):
    inputs = {}
    for directory, folders, names in os.walk(source):
        parent = Path(directory)
        folders[:] = sorted(name for name in folders
                            if name.casefold() != "private" and not _reparse(parent / name))
        for name in sorted(names):
            path = parent / name
            if path.suffix.lower() in SUFFIXES and not _reparse(path):
                inputs[path.relative_to(source).as_posix()] = path.read_bytes()
    return inputs


def repository(value):
    match = re.match(REPO, value, re.I)
    return match[1].lower().removesuffix(".git") if match else None


def declarations(inputs):
    if CATALOG not in inputs:
        return {}
    rows = json.loads(inputs[CATALOG].decode("utf-8-sig"))["projects"]
    return {f"星标项目介绍/{row[field]}": repository(row["url"])
            for row in rows for field in ("doc_md", "doc_html") if row.get(field)}


def declared_repo(path, data):
    if Path(path).suffix.lower() != ".md":
        return None
    for line in data.decode("utf-8-sig", errors="replace").splitlines()[:35]:
        if line.startswith("## "):
            break
        match = re.match(r"\s*\|\s*(?:项目)?(?:仓库|Repository)\s*\|[^|]*?" + REPO, line, re.I)
        if match:
            return match[1].lower().removesuffix(".git")
    return None


def put_once(path, data):
    check_write(path)
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{uuid4().hex}.part")
    try:
        temp.write_bytes(data)
        try:
            # Windows rename publishes on the same volume and rejects an existing target.
            os.rename(temp, path)
        except FileExistsError:
            pass
    finally:
        temp.unlink(missing_ok=True)


def archive(root, relative, data, sha, prior):
    if prior is not None:
        destination = prior["archive"]
    else:
        destination = f"{ZONE}/来源/导入原件/{relative}"
        initial = safe_path(root, destination)
        if initial.exists() and initial.read_bytes() != data:
            destination = str(Path(destination).with_name(
                f"{initial.stem}--{sha}{initial.suffix}")).replace("\\", "/")
    target = safe_path(root, destination)
    put_once(target, data)
    if target.read_bytes() != data:
        raise ValueError("fixed_archive_hash_mismatch")
    return destination


def link_from(page, target):
    return quote(Path(os.path.relpath(target, Path(page).parent)).as_posix(), safe="/")


def import_inputs(root, source, *, inputs=None):
    manifest = safe_path(root, MANIFEST)
    state = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {
        "source": str(source), "current": {}, "history": [], "projects": {}
    }
    if state["source"] != str(source):
        raise ValueError("source_root_changed")
    if inputs is None:
        inputs = scan(source)
    catalog = declarations(inputs)
    catalog_rows = {repository(row['url']): row for row in json.loads(inputs[CATALOG])["projects"]} if CATALOG in inputs else {}
    config = safe_path(root, f'{ZONE}/项目选型分类.json')
    families = {item['id']: family['name'] for family in json.loads(config.read_bytes())['families']
                for item in family['items']} if config.is_file() else {}
    previous = state["current"]
    missing = previous.keys() - inputs.keys()
    current, events = {}, []
    projects = state["projects"]
    for relative, data in inputs.items():
        sha = hashlib.sha256(data).hexdigest()
        old = previous.get(relative)
        moved = [path for path in missing if previous[path]["sha256"] == sha]
        if not old and len(moved) == 1 and sum(data == other for other in inputs.values()) == 1:
            old = previous[moved[0]]
        repo = declared_repo(relative, data) or catalog.get(relative)
        if old and not repo:
            repo = old["repo"]
        # An existing source keeps its project assignment until a human resolves a correction.
        aliases = {record["project"] for record in previous.values()
                   if record["repo"] == repo and record["project"]}
        project = old["project"] if old else catalog.get(relative)
        if not old and not project:
            project = next(iter(aliases)) if len(aliases) == 1 else repo if not aliases else None
        record = {
            "sha256": sha, "repo": repo, "project": project,
            "archive": archive(root, relative, data, sha, old if old and old["sha256"] == sha else None),
        }
        current[relative] = record
        if previous.get(relative) == record:
            continue
        kind = "new" if not old else "moved" if relative not in previous else "changed"
        event = {"kind": kind, "path": relative, "current": record, "previous": old}
        if kind == "moved":
            event["previous_path"] = moved[0]
        if old and old["project"] and old["repo"] != repo:
            event["kind"] = "repo_review"
        if not old and project and repo != project:
            event["kind"] = "repo_review"
        events.append(event)
    relocated = {event.get("previous_path") for event in events}
    for relative in sorted(missing - relocated):
        events.append({"kind": "missing", "path": relative, "previous": previous[relative]})

    for relative, record in current.items():
        project = record["project"]
        if not project or project in projects:
            continue
        _, name = project.split("/")
        row = catalog_rows.get(project, {})
        description = row.get('naming_description') or re.split(r'[，。；、]', row.get('tagline') or '用途待核', maxsplit=1)[0]
        title = project_title(row.get('name') or name, description[:80])
        family = project_family(families.get(project) or row.get('selection_family'), row.get('group'))
        page = project_page(ZONE, title, family)
        evidence = link_from(page, record["archive"])
        document = named_document(f"# {name}\n\n仓库 <https://github.com/{project}>\n\n[首次固定原件]({evidence})\n", title, [name, row.get('name')]).encode()
        if page in projects.values():
            raise ValueError('project_name_collision')
        path = safe_path(root, page)
        put_once(path, document)
        if path.read_bytes() != document:
            raise ValueError('project_name_collision')
        projects[project] = page
    if events:
        batch_id = len(state["history"]) + 1
        pending = f"{ENTRY}/第{batch_id:04d}批.md"
        lines = [f"# 开源资料第 {batch_id} 批", "", "沿固定原件独立判断是否需要更新档案。", ""]
        for event in events:
            lines.append(f"- {event['kind']} · {event['path']}")
            for key, label in (("current", "本版原件"), ("previous", "前版原件")):
                record = event.get(key)
                if record:
                    if record["repo"]:
                        lines.append(f"  - 资料仓库 `{record['repo']}`")
                    lines.append(f"  - [{label}]({link_from(pending, record['archive'])})")
            record = event.get("current") or event["previous"]
            if record["project"]:
                lines.append(f"  - [项目档案]({link_from(pending, projects[record['project']])})")
        # Archive and entry are recoverable before the manifest commits the batch.
        entry = safe_path(root, pending)
        contents = ("\n".join(lines) + "\n").encode()
        put_once(entry, contents)
        if entry.read_bytes() != contents:
            raise ValueError("pending_batch_conflict")
        state["history"].append({"entry": pending, "events": events})
        state["current"] = current
        atomic_json(manifest, state)
    return {"events": len(events), "files": len(current), "projects": len(projects)}


def run(root, source):
    scratch = Path(__file__).resolve().parents[2] / "_tmp"
    root = root.absolute()
    source = source.absolute()
    if any(part.casefold() == "private" for path in (source, root) for part in path.parts):
        raise ValueError("private_path_forbidden")
    # Only the expressly isolated pilot path is executable in this candidate.
    resolved_root = root.resolve()
    if not resolved_root.is_relative_to(scratch.resolve()) or resolved_root == scratch.resolve():
        raise ValueError("isolation_root_required")
    safe_path(source, "README.md")
    if (not source.is_dir() or resolved_root.is_relative_to(source.resolve())
            or source.resolve().is_relative_to(resolved_root)):
        raise ValueError("invalid_source_root")
    with restrict_writes(root, (f"{ZONE}/", f"{ENTRY}/", "state/locks/")):
        with zone_lock(root, "open-source"):
            return import_inputs(root, source.resolve())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vault", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.vault, args.source), ensure_ascii=False))

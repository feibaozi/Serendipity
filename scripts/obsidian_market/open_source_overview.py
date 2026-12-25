"""Build and publish a manually approved open-source library overview."""
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import stat

from .delivery import atomic_json, restrict_writes, safe_path
from .locking import zone_lock
from .naming import document_title
from .open_source_import import CATALOG, ENTRY, MANIFEST, ZONE, import_inputs, link_from, repository
from .open_source_trial import (
    FORMAL, LOCK, PROJECT, README, SKILL, SOURCE, fingerprint, read_optional, replace_navigation,
)

CANDIDATE = PROJECT / "v2/docs/releases/open-source-library-candidate"
OVERVIEW = f"{ZONE}/项目管理总览.md"
BASE = f"{ZONE}/项目总览.base"
CHART = f"{ZONE}/项目管理图表.png"
ABILITY_MAP = "星标项目介绍/能力地图.md"
MATRIX = "星标项目介绍/横向对照矩阵.md"
FIELDS = {
    "quant": "量化基础设施", "ai-finance": "AI × 金融", "stock-tools": "个股分析工具",
    "intel-content": "情报与内容", "frontend-ui": "前端与 UI 组件", "agent-tools": "AI Agent 工具",
}
FALLBACK_DATES = ("2026-11-26", "2026-11-27")
BEGIN, END = "<!-- open-source:begin -->", "<!-- open-source:end -->"
PROPERTIES_BEGIN, PROPERTIES_END = "# open-source:begin", "# open-source:end"


def write(root, relative, data):
    path = safe_path(root, relative)
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    replace_navigation(path, data)


def wiki(relative, label):
    return f"[[{relative.removesuffix('.md')}|{label}]]"


def block(data, contents, initial=""):
    original = data.decode("utf-8") if data is not None else initial
    if BEGIN in original or END in original:
        if original.count(BEGIN) != 1 or original.count(END) != 1 or original.index(BEGIN) > original.index(END):
            raise ValueError("invalid_managed_block")
        before, _, rest = original.partition(BEGIN)
        _, _, after = rest.partition(END)
        return f"{before}{BEGIN}\n{contents}\n{END}{after}".encode()
    return f"{original}\n\n{BEGIN}\n{contents}\n{END}\n".encode()


def source_inputs(source):
    catalog = safe_path(source, CATALOG).read_bytes()
    rows = json.loads(catalog)["projects"]
    names = [CATALOG, ABILITY_MAP, MATRIX, "01-研报与深度研究_参考项目详解.md"]
    names += [f"星标项目介绍/{row[key]}" for row in rows for key in ("doc_md", "doc_html") if row.get(key)]
    return {name: catalog if name == CATALOG else safe_path(source, name).read_bytes() for name in names}


def read_catalog(inputs):
    ability_names = {}
    for line in inputs[ABILITY_MAP].decode("utf-8-sig").splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) == 4 and len(cells[0]) == 2 and cells[0][1].isdigit():
            ability_names[cells[0]] = cells[2]
    rows = {}
    for row in json.loads(inputs[CATALOG])["projects"]:
        identity = repository(row["url"])
        if not identity or identity in rows:
            raise ValueError("invalid_or_duplicate_repository")
        row["field"] = FIELDS[row["group"]]
        row["labels"] = [ability_names[key] for key in dict.fromkeys(row["abilities"])]
        row["primary"] = next((ability_names[key] for key in row["primary_abilities"]), "待核")
        row["snapshot"] = row.get("snapshot_date")
        if row["snapshot"] is None and int(row["id"]) <= 26:
            row["snapshot"] = FALLBACK_DATES[int(int(row["id"]) >= 19)]
        if row.get("stars") is not None and not row["snapshot"]:
            raise ValueError("stars_date_required")
        rows[identity] = row
    return rows, ability_names


def chart(rows, fields, abilities):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.font_manager import FontProperties

    figure = Figure(figsize=(9, 10), facecolor="white", layout="constrained")
    FigureCanvasAgg(figure)
    font = FontProperties(fname=str(Path("C:/Windows/Fonts/msyh.ttc")), size=10)
    ranked = sorted((row for row in rows if row.get("stars") is not None),
                    key=lambda row: (-row["stars"], row["name"]))[:10]
    panels = (
        ("领域分布", fields.most_common(), "#37669a"),
        ("能力分布 · 前八", abilities.most_common(8), "#207d71"),
        ("GitHub Stars · 快照前十", [(row["name"], row["stars"]) for row in ranked], "#826093"),
    )
    for index, (title, pairs, color) in enumerate(panels, 1):
        axis = figure.add_subplot(3, 1, index)
        labels, values = zip(*reversed(pairs)) if pairs else ([], [])
        bars = axis.barh(range(len(values)), values, color=color)
        axis.set_yticks(range(len(labels)), labels, fontproperties=font)
        axis.bar_label(bars, labels=[f"{value:,}" for value in values], padding=4)
        axis.margins(x=.22)
        axis.set_title(title, loc="left", fontproperties=font)
        axis.tick_params(axis="x", bottom=False, labelbottom=False)
        for edge in axis.spines.values():
            edge.set_visible(False)
    output = BytesIO()
    figure.savefig(output, format="png", dpi=155)
    return output.getvalue()


def apply_reader_profile(row, document, names):
    """Preserve the findings of an adopted, source-backed reader edition."""
    marker = "<!-- reader-profile: "
    line = next((line for line in document.splitlines()
                 if line.startswith(marker) and line.endswith(" -->")), None)
    row["functions"] = [names[key] for key in row["primary_abilities"]]
    if line is None:
        return
    profile = json.loads(line.removeprefix(marker).removesuffix(" -->"))
    row["primary"] = profile["primary"]
    row["functions"] = list(dict.fromkeys([*row["functions"], *profile["functions"]]))
    row["labels"] = list(dict.fromkeys([*row["labels"], *profile["capabilities"]]))
    row["tagline"] = profile["summary"]


def refresh(root, inputs, watch_pages=()):
    from . import open_source_selection

    selection_enabled = safe_path(root, open_source_selection.CONFIG).is_file()
    frontend_ids = set()
    if selection_enabled:
        frontend_ids = {row["id"] for row in open_source_selection.selection_config(root)["frontend"]}
        watch_pages = list(watch_pages)
        if not any(page == open_source_selection.FRONT_PAGE for page, *_ in watch_pages):
            watch_pages.append((open_source_selection.FRONT_PAGE, "前端制作类项目",
                                "前端与 UI 组件", ("U1", "U2", "U3", "U4")))
    rows, names = read_catalog(inputs)
    state = json.loads(safe_path(root, MANIFEST).read_bytes())
    entries = state["current"]
    outputs = [OVERVIEW, CHART, BASE]
    links = {}
    for identity, row in rows.items():
        page = state["projects"][identity]
        existing = safe_path(root, page).read_text(encoding="utf-8")
        display_name = document_title(existing, row['name'])
        row['name'] = display_name
        header = ""
        if existing.startswith("---\n"):
            header, boundary, existing = existing[4:].partition("\n---\n")
            if not boundary:
                raise ValueError("invalid_project_frontmatter")
        apply_reader_profile(row, existing, names)
        properties = {
            "project_type": row["type"], "project_domain": row["field"],
            "primary_function": row["primary"], "functions": row["functions"],
            "capabilities": row["labels"], "stars": row.get("stars"), "stars_as_of": row["snapshot"],
        }
        if PROPERTIES_BEGIN in header or PROPERTIES_END in header:
            if (header.count(PROPERTIES_BEGIN) != 1 or header.count(PROPERTIES_END) != 1
                    or header.index(PROPERTIES_BEGIN) > header.index(PROPERTIES_END)):
                raise ValueError("invalid_managed_properties")
            before, _, rest = header.partition(PROPERTIES_BEGIN)
            _, _, after = rest.partition(PROPERTIES_END)
            header = "\n".join(part for part in (before.rstrip("\n"), after.lstrip("\n")) if part)
        if any(line.partition(":")[0] in properties for line in header.splitlines()):
            raise ValueError("manual_property_conflict")
        files = [entries[f"星标项目介绍/{row[key]}"]["archive"]
                 for key in ("doc_md", "doc_html") if row.get(key)]
        files.append(entries[CATALOG]["archive"])
        evidence = [wiki(file, "固定 Markdown" if file.endswith(".md") else
                         "固定 HTML" if file.endswith(".html") else "固定目录索引") for file in files]
        content = "\n".join([row["tagline"], "", " · ".join(evidence)])
        fields = [f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in properties.items()]
        frontmatter = "\n".join([*([header] if header else []), PROPERTIES_BEGIN, *fields, PROPERTIES_END])
        write(root, page, f"---\n{frontmatter}\n---\n".encode() + block(existing.encode(), content))
        links[identity] = wiki(page, display_name)
        outputs.append(page)

    fields = Counter(row["field"] for row in rows.values())
    capabilities = Counter(label for row in rows.values() for label in row["labels"])
    shapes = Counter(row["type"] for row in rows.values())
    dates = sorted({row["snapshot"] for row in rows.values() if row.get("stars") is not None})
    counts = lambda counts: "、".join(f"{name} {count} 项" for name, count in counts.most_common())
    lines = [
        f"本库共 **{len(rows)} 个项目**。按仓库去重，Stars 来自固定快照。",
        "", wiki(BASE, "全部项目与分类筛选"), "",
        "## 收藏分布与 Stars", "", f"![[{CHART}|720]]", "",
        f"Stars 快照日 · {'、'.join(dates) if dates else '待核'}。各项目采集日期见 Bases。",
        "",
        f"- 领域 · {counts(fields)}", f"- 形态 · {counts(shapes)}",
        f"- 能力待核 · {sum(not row['labels'] for row in rows.values())} 项", "",
    ]
    if not selection_enabled:
        lines.extend(["## 按需求找候选", ""])
        for key in ("A2", "U1", "U2", "O2"):
            candidates = [links[identity] for identity, row in rows.items() if key in row["abilities"]]
            if candidates:
                lines.append(f"- **{names[key]}** · " + "、".join(candidates))
        reviewed_functions = {}
        for identity, row in rows.items():
            if row["primary"] not in names.values() and row["primary"] != "待核":
                reviewed_functions.setdefault(row["primary"], []).append(links[identity])
        for function, candidates in reviewed_functions.items():
            lines.append(f"- **{function}** · " + "、".join(candidates))
        columns = ("U1", "U2", "U3", "U4")
        lines += ["", "## 前端与 UI 能力对照", "", "✓ 表示固定索引明确标注该能力。",
                  "", "| 项目 | " + " | ".join(names[key] for key in columns) + " |",
                  "| --- | --- | --- | --- | --- |"]
        for identity, row in rows.items():
            if row["group"] == "frontend-ui":
                marks = ["✓" if key in row["abilities"] else "待核" for key in columns]
                project_link = f"[{row['name']}]({link_from(OVERVIEW, state['projects'][identity])})"
                lines.append("| " + " | ".join([project_link, *marks]) + " |")
    lines += ["", "## 项目索引", ""]
    for field in fields:
        items = [f"{links[identity]}（{row['stars']:,}）" if row.get("stars") is not None else links[identity]
                 for identity, row in rows.items() if row["field"] == field]
        lines.extend([f"### {field}", "", "、".join(items), ""])
    watch_links = []
    for page, title, field, keys in watch_pages:
        existing = read_optional(root, page)
        if existing is None:
            raise ValueError("watch_page_must_be_created_on_request")
        matched = [f"- {links[identity]} · {row['tagline']}"
                   for identity, row in rows.items()
                   if (row["field"] == field and set(keys).intersection(row["abilities"]))
                   or (page == open_source_selection.FRONT_PAGE and identity in frontend_ids)]
        write(root, page, block(existing, "\n".join(["## 当前项目", "", *matched])))
        outputs.append(page)
        watch_links.append(f"- {wiki(page, title)}")
    lines += ["## 长期关注页", "", *(watch_links or ["由你提出关注主题后创建。"]), "",
              "## 固定依据", "",
              " · ".join(wiki(entries[name]["archive"], title) for name, title in (
                  (CATALOG, "收藏目录原件"), (ABILITY_MAP, "能力地图原件"), (MATRIX, "横向对照矩阵原件")))]
    write(root, OVERVIEW, block(read_optional(root, OVERVIEW), "\n".join(lines), "# 项目管理总览"))
    if read_optional(root, BASE) is None:
        write(root, BASE, (CANDIDATE / Path(BASE).name).read_bytes())
    write(root, CHART, chart(rows.values(), fields, capabilities))
    if selection_enabled:
        outputs.extend(open_source_selection.render(root))
    return list(dict.fromkeys(outputs))


def integrate(root, source, inputs, watch_pages=()):
    with zone_lock(root, "open-source"):
        result = import_inputs(root, source, inputs=inputs)
        outputs = refresh(root, inputs, watch_pages)
        state = json.loads(safe_path(root, MANIFEST).read_bytes())
        outputs.extend({record["archive"] for record in state["current"].values()})
        outputs.extend([MANIFEST, state["history"][-1]["entry"]])
        for name in ("首页.md", README):
            original = read_optional(root, name)
            link = "- " + wiki(OVERVIEW, "开源项目管理总览")
            if link.encode() not in original:
                marker = b"\r\n" if b"\r\n" in original else b"\n"
                write(root, name, original + marker + link.encode() + marker)
            outputs.append(name)
        skill = f"{ZONE}/{SKILL}"
        write(root, skill, (CANDIDATE / SKILL).read_bytes())
        return result, [*dict.fromkeys([*outputs, skill])]


def publish(stage, control):
    """Only publish the exact staged files and approved baseline, once."""
    permit = control / "permit.json"
    with zone_lock(control, "permit"):
        state = json.loads(permit.read_bytes())
        if state["phase"] != "open":
            raise ValueError("permit_closed")
        before, after = state["before"], state["after"]
        if set(before) != set(after) or any(not allowed_output(name) for name in after):
            raise ValueError("unexpected_output_path")
        files = {name: safe_path(stage, name).read_bytes() for name in after}
        if any(fingerprint(data) != after[name] for name, data in files.items()):
            raise ValueError("staged_output_changed")
        with restrict_writes(FORMAL, (*files, LOCK)), zone_lock(FORMAL, "open-source"):
            for name in files:
                if fingerprint(read_optional(FORMAL, name)) not in (before[name], after[name]):
                    raise ValueError(f"vault_conflict: {name}")
            for name, data in files.items():
                current = fingerprint(read_optional(FORMAL, name))
                if current != after[name]:
                    if current != before[name]:
                        raise ValueError(f"vault_conflict: {name}")
                    write(FORMAL, name, data)
                if name.startswith(f"{ZONE}/来源/导入原件/") and name.endswith(".md") and before[name] is None:
                    safe_path(FORMAL, name).chmod(stat.S_IREAD)
            if any(fingerprint(read_optional(FORMAL, name)) != after[name] for name in files):
                raise ValueError("published_output_changed")
        state["phase"] = "closed"
        atomic_json(permit, state)
    return len(files)


def allowed_output(name):
    from .open_source_selection import CONFIG, FAMILY_CHART, FRONT_CHART

    return name in {CONFIG, FAMILY_CHART, FRONT_CHART, "首页.md", README, BASE, OVERVIEW, CHART, MANIFEST, f"{ZONE}/{SKILL}"} or (
        name.startswith((f"{ZONE}/项目档案/", f"{ZONE}/来源/导入原件/",
                         f"{ZONE}/skills/starred-repo-library/", f"{ZONE}/维护记录/GitHub 星标 ")) or
        name == f"{ENTRY}/GitHub 星标待办.json" or
        name == f"{ZONE}/长期页/前端制作类项目.md" or
        name.startswith(f"{ENTRY}/第") and name.endswith("批.md"))

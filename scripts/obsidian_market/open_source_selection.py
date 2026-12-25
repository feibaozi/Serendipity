"""Source-backed selection guide and comparable frontend capability graphics."""
from collections import Counter
from html import escape
import json
from pathlib import Path

from .delivery import safe_path
from .open_source_import import CATALOG, MANIFEST, ZONE, link_from, repository
from .open_source_overview import OVERVIEW, BASE, wiki, write
from .naming import document_title

CONFIG = f"{ZONE}/项目选型分类.json"
FAMILY_CHART = f"{ZONE}/项目选型分类图.svg"
FRONT_CHART = f"{ZONE}/长期页/前端能力对照图.svg"
FRONT_PAGE = f"{ZONE}/长期页/前端制作类项目.md"
BEGIN, END = "<!-- selection:begin -->", "<!-- selection:end -->"
PROPERTY_BEGIN, PROPERTY_END = "# selection:begin", "# selection:end"
COMPARE_GUIDE = "\n".join([
    "组合筛选后直接勾选项目，能力对照表实时生成。双击知识库根目录或桌面的「启动知识库图表」即可使用，项目入库后点击面板「刷新项目」读取最新公开档案。",
    "", "[在独立窗口打开对比面板](http://127.0.0.1:8874/projects/compare)", "",
    '<iframe src="http://127.0.0.1:8874/projects/compare" width="100%" height="980" style="border:0;" title="项目选型对比"></iframe>', "",
    f"[[{BASE}|打开完整项目 Bases]]，可继续使用原生分类、排序和持久筛选。",
])


def selection_properties(document, fields):
    if not document.startswith("---\n"):
        raise ValueError("missing_project_frontmatter")
    header, boundary, body = document[4:].partition("\n---\n")
    if not boundary:
        raise ValueError("invalid_project_frontmatter")
    if PROPERTY_BEGIN in header or PROPERTY_END in header:
        if header.count(PROPERTY_BEGIN) != 1 or header.count(PROPERTY_END) != 1:
            raise ValueError("invalid_selection_properties")
        before, _, rest = header.partition(PROPERTY_BEGIN)
        _, boundary, after = rest.partition(PROPERTY_END)
        if not boundary:
            raise ValueError("invalid_selection_properties")
        header = "\n".join(part for part in (before.rstrip("\n"), after.lstrip("\n")) if part)
    if any(line.partition(":")[0] in fields for line in header.splitlines()):
        raise ValueError("selection_property_conflict")
    values = [f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in fields.items()]
    return "\n".join(["---", header, PROPERTY_BEGIN, *values, PROPERTY_END, "---", body])


def selection_config(root):
    return json.loads(safe_path(root, CONFIG).read_text(encoding="utf-8-sig"))


def replace_selection(document, contents):
    section = f"{BEGIN}\n{contents}\n{END}"
    if BEGIN in document or END in document:
        if document.count(BEGIN) != 1 or document.count(END) != 1:
            raise ValueError("invalid_selection_markers")
        before, _, rest = document.partition(BEGIN)
        _, boundary, after = rest.partition(END)
        if not boundary:
            raise ValueError("invalid_selection_markers")
        return before + section + after
    # Put the current guide before historical and generated indexes.
    heading, newline, body = document.partition("\n")
    return heading + newline + "\n" + section + "\n\n" + body.lstrip("\n")


def svg_text(x, y, value, *, anchor="start", size=15, color="#183542"):
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
            f'fill="{color}">{escape(str(value))}</text>')


def svg_canvas(height, contents, alt):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 {height}" '
            f'role="img" aria-label="{escape(alt, quote=True)}">'
            f'<rect width="720" height="{height}" rx="12" fill="#f6f9fa"/>'
            '<g font-family="Microsoft YaHei, Noto Sans CJK SC, sans-serif">'
            + "".join(contents) + "</g></svg>")


def family_graph(counts):
    height = 48 + len(counts) * 32
    max_count = max(1, *counts.values())
    parts = [svg_text(22, 27, "首要选型功能分布 · 每项目计一次", size=17)]
    for index, (name, count) in enumerate(counts.items()):
        y = 40 + index * 32
        width = 420 * count / max_count
        parts += [
            svg_text(22, y + 19, name, size=14),
            f'<rect x="252" y="{y}" width="{width}" height="23" rx="5" fill="#288079"/>',
            svg_text(262 + width, y + 18, count, size=14),
        ]
    return svg_canvas(height, parts, "按首要功能归类的项目数量图")


def frontend_graph(dimensions, rows):
    col_width = 65
    height = 100 + len(rows) * 29
    colors = {2: "#c2e5d8", 1: "#f4dfab", 0: "#e6edf0"}
    headings = {
        "组件/区块": ("组件", "区块"), "无障碍行为": ("无障碍", "行为"),
        "局部动效": ("局部动效",), "源码/Registry": ("源码", "Registry"),
        "Agent 接口": ("Agent", "接口"), "独立 HTML": ("独立", "HTML"),
        "Agent UI": ("Agent", "UI"), "移动端": ("移动端",),
    }
    parts = [svg_text(20, 25, "前端工具能力地图", size=18)]
    for col, label in enumerate(dimensions):
        x = 179 + col * col_width + 30
        for line, chunk in enumerate(headings.get(label, (label,))):
            parts.append(svg_text(x, 49 + 15 * line, chunk, anchor="middle", size=12))
    for index, row in enumerate(rows):
        y = 72 + index * 29
        parts.append(svg_text(15, y + 19, row["name"], size=13))
        for col, mark in enumerate(row["marks"]):
            x = 179 + col * col_width
            parts.append(f'<rect x="{x}" y="{y}" width="60" height="25" rx="5" fill="{colors[mark]}"/>')
            cx, cy = x + 30, y + 12.5
            if mark == 2:
                parts.append(f'<circle cx="{cx}" cy="{cy}" r="4.5" fill="#183542"/>')
            elif mark == 1:
                parts.append(f'<circle cx="{cx}" cy="{cy}" r="5" fill="none" stroke="#183542"/>'
                             f'<path d="M{cx} {cy-5}a5 5 0 0 0 0 10Z" fill="#183542"/>')
            else:
                parts.append(f'<path d="M{cx-5} {cy}H{cx+5}" stroke="#657680" stroke-width="1.5"/>')
    parts.append(svg_text(15, height - 9, "● 明确支持　◐ 部分或间接支持　— 本轮档案未建立该能力依据", size=12))
    return svg_canvas(height, parts, "前端项目能力对照矩阵")


def render(root):
    """Refresh two existing notes and the source-aligned graphics from the curated catalog."""
    config = selection_config(root)
    state = json.loads(safe_path(root, MANIFEST).read_bytes())
    project_paths = dict(state["projects"])
    # Explicit website entries are independent of the GitHub manifest.
    for family in config["families"]:
        for item in family["items"]:
            if "path" in item:
                path = item["path"]
                if not path.startswith(f"{ZONE}/项目档案/web/"):
                    raise ValueError("invalid_website_path")
                if not safe_path(root, path).is_file():
                    raise ValueError("missing_website")
                project_paths[item["id"]] = path
    web_dir = safe_path(root, f"{ZONE}/项目档案/web")
    if web_dir.is_dir():
        for entry in sorted(web_dir.iterdir()):
            if entry.suffix.lower() != ".md":
                continue
            path = f"{ZONE}/项目档案/web/{entry.name}"
            if safe_path(root, path).is_file() and path not in project_paths.values():
                project_paths[f"web:{entry.stem}"] = path
    names = {}
    catalog = json.loads(safe_path(root, state["current"][CATALOG]["archive"]).read_bytes())
    catalog_names = {repository(row["url"]): row["name"] for row in catalog["projects"]}
    for key, path in project_paths.items():
        note = safe_path(root, path).read_text(encoding="utf-8")
        heading = next((line[2:] for line in note.splitlines() if line.startswith("# ")), Path(path).stem)
        names[key] = document_title(note, catalog_names.get(key, heading) if key in state["projects"] else heading)
    for row in config["frontend"]:
        path = project_paths[row['id']]
        names[row['id']] = document_title(safe_path(root, path).read_text(encoding='utf-8'), row['name'])

    seen = set()
    counts = Counter()
    overview = [
        "## 按任务查找工具", "",
        f"覆盖 **{len(state['projects'])} 个 GitHub 项目**和 **{len(project_paths) - len(state['projects'])} 个独立网站**。",
        "首要功能按一个项目计一次；同类对照基于已采纳的项目档案，适用场景属于选型判断。项目名称可点击回查。",
        "", "## 交互式筛选与自由对比", "",
        COMPARE_GUIDE,
        "Stars 仅为有日期的快照，空值代表无可比数据；技术栈空白表示待核。", "",
        f"![[{BASE}#项目筛选]]", "",
        "## 功能分类索引", "",
        "| 首要功能 | 数量 | 适用任务 |", "| --- | ---: | --- |",
    ]
    detail = []
    metadata = {}
    for family in config["families"]:
        items = family["items"]
        title = family["name"]
        if title in counts:
            raise ValueError("duplicate_selection_family")
        overview.append(f"| [[#{title}]] | {len(items)} | {family['purpose']} |")
        counts[title] = len(items)
        detail += ["", f"### {title}", "", "| 项目 | 什么时候选 | 关键能力 / 差异 | 使用边界 |",
                   "| --- | --- | --- | --- |"]
        for item in items:
            key = item["id"]
            if key in seen or key not in project_paths:
                raise ValueError(f"invalid_selection_identity: {key}")
            seen.add(key)
            metadata[key] = {
                "selection_family": title, "tech_stack": item.get("tech_stack", []),
                "selection_best_for": item["best_for"], "selection_distinctive": item["distinctive"],
                "selection_boundary": item["boundary"],
            }
            if "path" in item:
                metadata[key].update({field: item[field] for field in ("functions", "capabilities") if field in item})
            link = f"[{names[key]}]({link_from(OVERVIEW, project_paths[key])})"
            detail.append(f"| {link} | {item['best_for']} | {item['distinctive']} | {item['boundary']} |")
    unclassified = sorted(set(project_paths) - seen)
    if unclassified:
        counts["待归类"] = len(unclassified)
        overview.append(f"| [[#待归类]] | {len(unclassified)} | 后续采编补齐选型及边界 |")
        detail += ["", "### 待归类", "", *[f"- {wiki(project_paths[key], names[key])}" for key in unclassified]]
    overview += ["", f"前端详细选型与能力矩阵 → {wiki(FRONT_PAGE, '前端制作类项目')}",
                 "", "## 功能分类分布", "", f"![[{FAMILY_CHART}|720]]",
                 "", "## 同类项目选型对照", *detail]

    frontend = config["frontend"]
    dims = config["frontend_dimensions"]
    if len(dims) != 8 or len({row["id"] for row in frontend}) != len(frontend):
        raise ValueError("invalid_frontend_matrix")
    front = [
        "## 快速选型", "",
        "从目标交付物出发：完整界面、局部动效、行为原语与交互式解释页可以独立选择。",
        "", "| 项目 | 技术环境 | 交付方式 | 适合的任务 |", "| --- | --- | --- | --- |",
    ]
    for row in frontend:
        if row["id"] not in project_paths or len(row["marks"]) != len(dims) or set(row["marks"]) - {0, 1, 2}:
            raise ValueError("invalid_frontend_row")
        link = f"[{names[row['id']]}]({link_from(FRONT_PAGE, project_paths[row['id']])})"
        front.append(f"| {link} | {row['stack']} | {row['delivery']} | {row['choice']} |")
    front += [
        "", "## 能力地图", "",
        "● 明确支持（已有档案依据），◐ 部分或间接支持（需配合其它代码、工具或条件），— 本轮档案未建立该能力依据。符号不表示质量评分、运行实测或市场排名。",
        "", f"![[{FRONT_CHART}|720]]", "",
        "| 项目 | " + " | ".join(dims) + " |", "| --- | " + " | ".join(["---"] * len(dims)) + " |",
    ]
    marks = {2: "●", 1: "◐", 0: "—"}
    for row in frontend:
        link = f"[{names[row['id']]}]({link_from(FRONT_PAGE, project_paths[row['id']])})"
        front.append("| " + " | ".join([link, *(marks[m] for m in row["marks"])]) + " |")
    front += [
        "", "## 典型场景的组合选择", "",
        "- **已有设计稿，搭规范化后台**：HeroUI 可较快形成统一组件外观；自有视觉规范与复杂交互用 Radix 原语。已有 Tailwind 页面可先参照 Preline 区块。三者按工程技术栈和组件交付方式选择。",
        "- **设计 Agent 对话产品**：BoardUI 或 beUI 查对话、输入、过程反馈；Libraries.dev 增强等待等局部效果。业务状态、错误和取消语义仍由应用验证。",
        "- **打磨微交互**：Libraries.dev 提供独立 npm 效果，bencho 提供动作区块，beUI 提供更丰富的可复制组件。按现有依赖、交付源码方式和授权选择。",
        "- **架构图或技术说明页**：Archify 适合来源绑定的关系图；GenOffice 适合从设计 brief 交付可编辑页面或办公资料。需要复用前端代码时再选择 Watermelon 等组件目录。",
        "- **Web 与移动端并行**：beUI 的 Web 和 React Native 素材可分别检索，按目标平台的实现和依赖核对。",
        "", "以上为目前档案的使用归纳，各项许可、技术版本与实际效果仍需在选用时查原文。下方历史对照和当前项目索引保留。",
    ]
    outputs = {
        OVERVIEW: replace_selection(safe_path(root, OVERVIEW).read_text(encoding="utf-8"), "\n".join(overview)),
        FRONT_PAGE: replace_selection(safe_path(root, FRONT_PAGE).read_text(encoding="utf-8"), "\n".join(front)),
        FAMILY_CHART: family_graph(counts),
        FRONT_CHART: frontend_graph(dims, [{**row, 'name': names[row['id']].split('｜')[-1][:12]} for row in frontend]),
    }
    for key, path in project_paths.items():
        fields = {"selection_name": names[key], **metadata.get(key, {
            "selection_family": "待归类", "tech_stack": [], "selection_best_for": None,
            "selection_distinctive": None, "selection_boundary": None,
        })}
        document = safe_path(root, path).read_text(encoding="utf-8")
        updated = selection_properties(document, fields)
        if updated != document:
            outputs[path] = updated
    for path, content in outputs.items():
        write(root, path, content.encode("utf-8"))
    return list(outputs)

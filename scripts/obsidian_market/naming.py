"""Human-readable document names independent of source identity."""
import json
import re
from pathlib import PurePosixPath

import yaml


def filename(title):
    title = re.sub(r'[<>:"/\\|?*#\[\]^\x00-\x1f]', ' ', str(title))
    title = re.sub(r'\s+', ' ', title).strip(' .')
    if not title or len(title) > 120:
        raise ValueError('invalid_document_name')
    return title


def project_title(name, description):
    return filename(name) + '｜' + filename(description)


def document_title(document, default):
    if document.startswith('---\n'):
        header, boundary, _ = document[4:].partition('\n---\n')
        if boundary:
            properties = yaml.safe_load(header) or {}
            return properties.get('canonical_name') or default
    return default


def named_document(document, title, aliases):
    header, body = '', document
    if document.startswith('---\n'):
        header, boundary, body = document[4:].partition('\n---\n')
        if not boundary:
            raise ValueError('invalid_document_header')
    properties = yaml.safe_load(header) or {}
    if 'canonical_name' in properties or 'aliases' in properties:
        raise ValueError('existing_naming_properties')
    heading = re.search(r'^# (.+)$', body, re.M)
    if heading:
        aliases = [*aliases, heading[1]]
        body = body[:heading.start()] + '# ' + title + body[heading.end():]
    else:
        body = '# ' + title + '\n\n' + body
    names = list(dict.fromkeys(value for value in aliases if value and value != title))
    metadata = [f'canonical_name: {json.dumps(title, ensure_ascii=False)}',
                f'aliases: {json.dumps(names, ensure_ascii=False)}']
    return '\n'.join(['---', *([header] if header else []), *metadata, '---', body])


PROJECT_FAMILIES = (
    '界面组件与设计系统', '视觉动效与交互反馈', '可视解释与内容交付',
    '量化研究与策略回测', '金融 AI 与策略模型', '公司与市场研究',
    '技术指标与图表信号', 'Agent 运行与开发工具', '新闻情报与数据仪表盘',
    '工作流编排', '资源发现与持续策展', '音乐相关工具研究', '待归类',
)


def project_family(value=None, group=None):
    if value is not None and value not in PROJECT_FAMILIES:
        raise ValueError('invalid_project_family')
    return value or {'quant': '量化研究与策略回测', 'ai-finance': '金融 AI 与策略模型',
                     'agent-tools': 'Agent 运行与开发工具'}.get(group, '待归类')


def project_page(zone, title, family):
    return f'{zone}/项目档案/{project_family(family)}/{filename(title)}.md'


def is_project_page(zone, page):
    path = PurePosixPath(page)
    return (path.parent.parent.as_posix() == f'{zone}/项目档案'
            and path.parent.name in PROJECT_FAMILIES and path.suffix == '.md')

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


def repository_page(zone, repo, title):
    owner, _ = repo.split('/')
    return f'{zone}/项目档案/{owner}/{filename(title)}.md'


def is_repository_page(zone, repo, page):
    owner, _ = repo.split('/')
    path = PurePosixPath(page)
    return path.parent.as_posix() == f'{zone}/项目档案/{owner}' and path.suffix == '.md'

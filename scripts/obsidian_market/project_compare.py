"""Read the public project catalog for the local, read-only comparison panel."""
import json
from pathlib import Path, PurePosixPath

import yaml

from .delivery import safe_path
from .open_source_import import MANIFEST, ZONE
from .open_source_selection import CONFIG


def catalog(root):
    manifest = json.loads(safe_path(root, MANIFEST).read_bytes())
    config = json.loads(safe_path(root, CONFIG).read_bytes())
    paths = dict(manifest['projects'])
    for family in config['families']:
        for item in family['items']:
            if 'path' in item:
                paths[item['id']] = item['path']
    web = safe_path(root, f'{ZONE}/项目档案/web')
    if web.is_dir():
        for entry in sorted(web.glob('*.md')):
            relative = f'{ZONE}/项目档案/web/{entry.name}'
            if relative not in paths.values():
                paths[f'web:{entry.stem}'] = relative
    frontend = {row['id']: row for row in config['frontend']}
    dims = config['frontend_dimensions']
    rows = []
    if len(set(paths.values())) != len(paths):
        raise ValueError('duplicate_project_path')
    for identity, relative in paths.items():
        path = PurePosixPath(relative)
        if (not relative.startswith(f'{ZONE}/项目档案/') or path.suffix != '.md'
                or any(part.casefold() == 'private' for part in path.parts)):
            raise ValueError('invalid_project_path')
        text = safe_path(root, relative).read_text(encoding='utf-8-sig')
        header, boundary, body = text[4:].partition('\n---\n') if text.startswith('---\n') else ('', '', text)
        if text.startswith('---\n') and not boundary:
            raise ValueError('invalid_project_header')
        try:
            fields = yaml.safe_load(header) or {}
        except yaml.YAMLError as error:
            raise ValueError('invalid_project_header') from error
        if not isinstance(fields, dict):
            raise ValueError('invalid_project_header')
        heading = next((line[2:] for line in body.splitlines() if line.startswith('# ')), path.stem)
        def labels(key):
            value = fields.get(key)
            return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
        row = {'id': identity, 'path': relative, 'name': fields.get('canonical_name') or fields.get('selection_name') or heading,
               'family': fields.get('selection_family') or '待归类',
               'primary': fields.get('primary_function'), 'type': fields.get('project_type'),
               'tech': labels('tech_stack'), 'functions': labels('functions'), 'capabilities': labels('capabilities'),
               'stars': fields.get('stars'), 'stars_date': str(fields['stars_as_of']) if fields.get('stars_as_of') else None,
               'best_for': fields.get('selection_best_for'), 'distinctive': fields.get('selection_distinctive'),
               'boundary': fields.get('selection_boundary')}
        if identity in frontend:
            row['matrix'] = dict(zip(dims, frontend[identity]['marks'], strict=True))
            row['delivery'] = frontend[identity]['delivery']
        rows.append(row)
    return {'projects': rows, 'dimensions': dims, 'vault_name': Path(root).name}

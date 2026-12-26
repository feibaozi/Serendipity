"""Project identity and location are independent of the functional folder."""
import json

from .delivery import safe_path
from .naming import is_project_page

WEBSITE_INDEX = 'state/unified-clips.json'


def registered_projects(root, zone, repositories, config):
    paths = dict(repositories)
    for family in config['families']:
        for item in family['items']:
            if 'path' in item:
                paths[item['id']] = item['path']
    index = safe_path(root, WEBSITE_INDEX)
    if index.is_file():
        for key, item in json.loads(index.read_bytes()).items():
            page = item.get('page', '')
            if not page.startswith(f'{zone}/项目档案/'):
                continue
            if page not in paths.values():
                paths[f'web:{key}'] = page
    if len(set(paths.values())) != len(paths) or any(not is_project_page(zone, p) for p in paths.values()):
        raise ValueError('invalid_project_registry')
    return paths

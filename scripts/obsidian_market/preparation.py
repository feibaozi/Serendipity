"""Read-only S4 readiness checks. No enqueue, publication or activation entry point."""
import argparse
import json
from pathlib import Path

from . import vault
from .delivery import safe_path, validate_material
from .news_time import publication_time

FORMAL_ROOT = Path('D:/个人知识库')
PAGES = (
    '长期页/市场/市场环境.md', '长期页/资产/黄金.md',
    '长期页/资产/国际原油.md', '长期页/产业链/昇腾产业链.md',
)


def check_library(root):
    """Check only explicit public files; never traverse the library or private."""
    root = Path(root).absolute()
    if root != FORMAL_ROOT.absolute():
        raise ValueError('formal_root_not_allowed')
    # Reject symlinks/junctions before opening any content.
    safe_path(root, 'vault.json')
    zones = vault.config(root)
    zone = next(z for z in zones if z['name'] == 'Serendipity')
    if set(zone['pages']) != set(PAGES):
        raise ValueError('formal_pages_mismatch')
    focus = vault.load(root, 'selection-focus.json')
    if focus.get('source_scope') != {
            'news': 'enabled', 'research': 'disabled_until_separately_decided'}:
        raise ValueError('formal_source_scope_mismatch')
    pages = []
    for page in PAGES:
        relative = '分区/Serendipity/' + page
        text = vault.read(root, relative)
        if not vault.protected(text):
            raise ValueError('all_initial_pages_require_user_review')
        pages.append(dict(path=relative, sha256=vault.sha(text), user_review=True))
    return dict(status='prepared_not_enabled', root=str(root), pages=pages,
                focus=focus['focus'], private_policy='do_not_read_or_enumerate',
                formal_delivery_enabled=False)


def prepare_news(snapshot, result):
    """Map a normal workflow snapshot without reading a database or publishing."""
    # Import only when used by the backend, which already has app on its path.
    from app.news_policy.personal_knowledge import selection_news_material
    timing = publication_time(snapshot['source'], snapshot['published_at'])
    if timing['status'] == 'hold':
        return dict(status='hold', reason=timing['reason'], publication_time=timing,
                    formal_delivery_enabled=False)
    snapshot = dict(snapshot, published_at=timing['normalized'])
    material = selection_news_material(snapshot, synthetic=False, publication_time=timing)
    material['metadata']['publication_time'] = timing
    validate_material(material)
    if not material['metadata']['source_id'].strip():
        raise ValueError('source_id_required')
    # Keep origin URL if supplied; never invent one or fetch missing full text.
    url = snapshot['fields'].get('url')
    if url:
        material['metadata']['source_url'] = url
    full = material['metadata']['text_kind'] == 'full'
    return dict(status='ready_for_agent_screening' if full else 'hold',
                reason='agent_judgment_required' if full else 'full_text_required',
                material=material,
                workflow_context=dict(trigger='news_pipeline',
                    news_id=snapshot['material_id'],
                    targeted_status=result['targeted']['status'],
                    shared_status=result['shared']['status'],
                    navigation=result['targeted'].get('navigation', {})),
                formal_delivery_enabled=False)


def prepare_article(article, result):
    """Normalize a copy before the existing workflow's strict snapshot factory."""
    from app.news_policy.event_profile import make_material
    timing = publication_time(article['source_id'], article.get('published_at'))
    if timing['status'] == 'hold':
        return dict(status='hold', reason=timing['reason'], publication_time=timing,
                    formal_delivery_enabled=False)
    normalized = dict(article, published_at=timing['normalized'])
    if timing['precision'] == 'day':
        fields = {key: article.get(key) or '' for key in ('title', 'content', 'summary')}
        if any(not isinstance(value, str) for value in fields.values()):
            raise ValueError('source_text_invalid')
        field = 'content' if fields['content'].strip() else 'summary' if fields['summary'].strip() else 'title'
        snapshot = dict(material_id=article['news_id'], source=article['source_id'],
                        published_at=timing['normalized'], body_field=field, fields=fields)
    else:
        snapshot = make_material(normalized)
    # Provenance is the database source ID, not a human-readable publisher alias.
    snapshot['source'] = article['source_id']
    prepared = prepare_news(snapshot, result)
    prepared['material']['metadata']['publication_time'] = timing
    if article.get('url'):
        prepared['material']['metadata']['source_url'] = article['url']
    return prepared


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    print(json.dumps(check_library(args.root), ensure_ascii=False, indent=2))

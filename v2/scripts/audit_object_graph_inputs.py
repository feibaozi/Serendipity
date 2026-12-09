"""Read-only G0 inventory. Never imports application services or initializes DB."""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

import yaml


ROOT = Path(__file__).resolve().parents[2]
PROTECTED_TABLES = (
    'news_policy_raw_v2', 'news_archive_index_v2', 'stock_daily_v2',
    'stock_financial_v2', 'stock_basic_v2', 'trade_calendar_v2',
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root: Path, database: Path) -> dict:
    configs, nodes, issues, fingerprints = [], [], [], {}
    references = defaultdict(list)
    for path in sorted((root / 'config/domains').glob('*.yaml')):
        if path.name.startswith('_'):
            continue
        fingerprints[path.relative_to(root).as_posix()] = digest(path)
        config = yaml.safe_load(path.read_text(encoding='utf-8'))
        domain = config.get('domain', {})
        domain_id = domain.get('id')
        if domain_id != path.stem:
            issues.append({'domain_id': domain_id, 'issue': 'domain_filename_mismatch'})
        row = {'domain_id': domain_id, 'path': path.relative_to(root).as_posix(), 'chains': []}
        seen = set()
        for ref in config.get('chains', []):
            chain_path = (root / 'config' / ref).resolve()
            if not chain_path.is_relative_to((root / 'config/chains').resolve()):
                raise ValueError('chain reference outside config/chains')
            relative = chain_path.relative_to(root).as_posix()
            fingerprints[relative] = digest(chain_path)
            chain = json.loads(chain_path.read_text(encoding='utf-8'))
            row['chains'].append(relative)
            records = [dict(node, layer=layer['layer']) for layer in chain['layers'] for node in layer['nodes']]
            local_ids = {node['id'] for node in records}
            for node in records:
                key = (domain_id, node['id'])
                if key in seen:
                    issues.append({'domain_id': domain_id, 'node_id': node['id'], 'issue': 'duplicate_node'})
                seen.add(key)
                codes = list(node.get('a_share_tickers') or [])
                names = list((node.get('stocks') or {}).get('a_share') or [])
                mapping = [dict(code=str(code), name=names[i] if i < len(names) else None)
                           for i, code in enumerate(codes)]
                leaf = not any(n.get('parent') == node['id'] for n in records)
                item = {'domain_id': domain_id, 'node_id': node['id'], 'name': node['name'],
                        'layer': node['layer'], 'parent': node.get('parent'), 'leaf': leaf,
                        'description': node.get('description', ''), 'stock_mappings': mapping,
                        'has_research_profile': bool(node.get('research_profile')),
                        'disposition': 'retain_research_identity; resolve_canonical_identity_before_rebuild'}
                nodes.append(item)
                if node.get('parent') and node['parent'] not in local_ids:
                    issues.append({'domain_id': domain_id, 'node_id': node['id'], 'issue': 'missing_parent'})
                if len(codes) != len(names):
                    issues.append({'domain_id': domain_id, 'node_id': node['id'], 'issue': 'mapping_length_mismatch'})
                for pair in mapping:
                    references[pair['code'].partition('.')[0]].append({**pair, 'node': list(key)})
        configs.append(row)

    names = defaultdict(list)
    for node in nodes:
        normalized = unicodedata.normalize('NFKC', node['name']).casefold().strip()
        names[normalized].append({'domain_id': node['domain_id'], 'node_id': node['node_id'],
                                  'name': node['name'], 'description': node['description']})
    duplicate_names = [items for items in names.values() if len(items) > 1]

    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA query_only=ON')
        conn.execute('BEGIN')
        tables = {row['name'] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        table_report = []
        for name in sorted(tables):
            quoted = '"' + name.replace('"', '""') + '"'
            columns = [dict(row) for row in conn.execute(f'PRAGMA table_info({quoted})')]
            foreign_keys = [dict(row) for row in conn.execute(f'PRAGMA foreign_key_list({quoted})')]
            related = name.startswith(('news_', 'evidence_', 'text_', 'knowledge_', 'catalyst_')) or name in {
                'raw_evidence_v2', 'score_evidence_link_v2',
            }
            count = conn.execute(f'SELECT COUNT(*) FROM {quoted}').fetchone()[0] if related or name in PROTECTED_TABLES else None
            table_report.append({'table': name, 'rows': count, 'columns': [c['name'] for c in columns],
                                 'foreign_keys': foreign_keys,
                                 'disposition': 'protect_source' if name in PROTECTED_TABLES else
                                     'audit_exact_ids_before_replacing_news_derivatives' if related else 'retain'})
        registered = defaultdict(set)
        if 'stock_basic_v2' in tables:
            for stock in conn.execute('SELECT stock_code,stock_name FROM stock_basic_v2'):
                registered[stock['stock_code']].add(stock['stock_name'])
        unregistered = sorted(set(references) - set(registered))
        name_disagreements = [
            {'code': code, 'registered_names': sorted(n for n in registered[code] if n), 'config_references': refs}
            for code, refs in references.items() if code in registered
            and any(ref['name'] and ref['name'] not in registered[code] for ref in refs)
        ]
        match_states = [dict(row) for row in conn.execute(
            'SELECT processing_status,match_result,COUNT(*) AS rows FROM news_object_match_v2 '
            'GROUP BY processing_status,match_result')] if 'news_object_match_v2' in tables else []
        conn.rollback()

    calls = []
    for subtree in ('v2/backend/app', 'v2/frontend/src'):
        for path in sorted((root / subtree).rglob('*')):
            if path.suffix not in {'.py', '.ts', '.tsx'}:
                continue
            for line_no, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
                if re.search(r'process_matching_work|load_matching_scopes|materialize_missing_confirmed_interpretations|'
                             r'build_text_formal_input|calculate_text_evidence_scores|finalize_news_intake_lifecycle|'
                             r'TextEvidenceScorePanel|text-scores', line):
                    calls.append({'path': path.relative_to(root).as_posix(), 'line': line_no, 'code': line.strip()})
    assert all(digest(root / name) == value for name, value in fingerprints.items())
    return {
        'created_at': datetime.now(timezone.utc).isoformat(), 'database_mode': 'mode=ro; query_only=ON; read transaction',
        'summary': {'domains': len(configs), 'nodes': len(nodes), 'leaf_nodes': sum(n['leaf'] for n in nodes),
                    'unique_stock_codes': len(references), 'explicit_stock_mapping_occurrences': sum(len(v) for v in references.values()),
                    'duplicate_name_groups': len(duplicate_names), 'nodes_with_research_profile': sum(n['has_research_profile'] for n in nodes),
                    'tables': len(tables), 'call_sites': len(calls), 'issues': len(issues)},
        'config_fingerprints': fingerprints, 'domains': configs, 'nodes': nodes,
        'same_name_candidates_not_identity_decisions': duplicate_names, 'issues': issues,
        'unregistered_stock_codes': unregistered, 'stock_name_disagreements': name_disagreements,
        'tables': table_report, 'old_match_states': match_states, 'call_sites': calls,
        'deletion_authorized': False,
        'next': 'Resolve identity from definitions and sources; names alone never authorize merging or deleting.',
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / '_tmp').resolve()):
        parser.error('audit output must stay under project _tmp')
    report = inventory(ROOT, ROOT / 'data/serendipity_v2.db')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['summary'], ensure_ascii=True))
    print('Unregistered codes:', report['unregistered_stock_codes'])
    print('Stock-name disagreements:', len(report['stock_name_disagreements']))

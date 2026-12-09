"""Evidence-bound admission, currently restricted to synthetic isolated vaults."""
import argparse
import json
from pathlib import Path

from . import vault
from .delivery import validate_material


POLICY_VERSION = 'personal-selection-v1'
NEWS_VALUES = {'stage_change', 'structural_change', 'policy_change',
               'market_regime', 'distinct_viewpoint', 'correction'}
RESEARCH_VALUES = {'long_term_question', 'new_mechanism', 'evidence_comparison',
                   'correct_prior_research', 'reviewable_judgment', 'meaningful_boundary'}


def isolated_root(root):
    root = Path(root).resolve()
    project = Path(__file__).resolve().parents[2]
    if not any(root.is_relative_to(project / prefix) for prefix in ('v2/docs/audits', '_tmp')):
        raise ValueError('synthetic_isolation_required')
    return root


def source_enabled(root, kind):
    """Fail closed against the exact source scope frozen in the library config."""
    root = isolated_root(root)
    scope = vault.load(root, 'selection-focus.json').get('source_scope')
    if not isinstance(scope, dict):
        raise ValueError('source_scope_required')
    if kind not in {'news', 'research'}:
        return False
    state = scope.get(kind)
    if state == 'enabled':
        return True
    if state in {'disabled', 'disabled_until_separately_decided'}:
        return False
    raise ValueError('source_scope_state_invalid')


def existing(root, reference):
    """Look up exact versions without scanning other directories."""
    from .delivery import TOKEN
    if set(reference) != {'id', 'version'} or any(
            not isinstance(v, str) or not TOKEN.fullmatch(v) for v in reference.values()):
        raise ValueError('invalid_reference')
    name = reference['id'] + '--' + reference['version'] + '.md'
    for prefix in ('入口区/Serendipity/', '分区/Serendipity/来源/'):
        path = vault.safe_path(root, prefix + name)
        if path.exists():
            material = vault.parse(path.read_text(encoding='utf-8'))
            if any(material[k] != reference[k] for k in reference):
                raise ValueError('stored_identity_mismatch')
            return material
    return None


def evidence_error(material, judgment):
    citations = judgment.get('evidence', [])
    if not citations:
        return 'supporting_quote_required'
    for quote in citations:
        start, end = quote.get('start'), quote.get('end')
        if (type(start) is not int or type(end) is not int or start < 0 or end <= start
                or end > len(material['body'])
                or material['body'][start:end] != quote.get('quote')):
            return 'quote_not_in_material'
    return None


def source_relation_error(root, material, judgment):
    relation = judgment.get('source_relation')
    correction = judgment.get('value_kind') == 'correction'
    if relation is None:
        return 'changed_source_version_required' if correction else None
    if material.get('kind') != 'news' or not correction:
        return 'source_relation_requires_news_correction'
    if not isinstance(relation, dict) or set(relation) != {'type', 'target', 'evidence'}:
        return 'source_relation_invalid'
    if relation['type'] not in {'correction', 'withdrawal'}:
        return 'source_relation_type_invalid'
    target = relation['target']
    if (not isinstance(target, dict) or set(target) != {'id', 'version'}
            or any(not isinstance(value, str) for value in target.values())):
        return 'source_relation_target_invalid'
    if target == {key: material[key] for key in ('id', 'version')}:
        return 'source_relation_self_reference'
    citation = relation['evidence']
    if not isinstance(citation, dict) or set(citation) != {'start', 'end', 'quote'}:
        return 'source_relation_evidence_invalid'
    start, end = citation.get('start'), citation.get('end')
    if (type(start) is not int or type(end) is not int or start < 0 or end <= start
            or end > len(material['body'])
            or material['body'][start:end] != citation.get('quote')):
        return 'source_relation_evidence_invalid'
    prior = existing(root, target)
    if prior is None:
        return 'related_source_version_missing'
    if prior.get('kind') != 'news':
        return 'related_source_kind_invalid'
    return None


def record_source_relation(root, material, relation):
    source = {key: material[key] for key in ('id', 'version')}
    identity_value = {
        'schema': 'serendipity-source-relation-v1',
        'type': relation['type'], 'source': source, 'target': relation['target'],
    }
    identity = vault.sha(json.dumps(identity_value, ensure_ascii=False, sort_keys=True))
    value = {**identity_value, 'relation_id': identity,
             'evidence': relation['evidence']}
    relative = 'state/selection-source-relations/' + identity + '.json'
    path = vault.safe_path(root, relative)
    if path.exists():
        if vault.load(root, relative) != value:
            raise ValueError('source_relation_collision')
    else:
        vault.atomic_json(path, value)
    return {'relation_id': identity, 'path': relative,
            'sha256': vault.sha(json.dumps(value, ensure_ascii=False, sort_keys=True))}


def assess(packet):
    material, judgment = packet['material'], packet['judgment']
    if material.get('status') != 'succeeded':
        return 'skip', 'material_not_successful'
    validate_material(material)
    if material['kind'] not in {'news', 'research', 'notice', 'interval'}:
        return 'skip', 'unsupported_material_kind'
    metadata = material.get('metadata', {})
    if not metadata.get('source_id') or not judgment.get('reason', '').strip():
        return 'hold', 'provenance_or_reason_missing'
    if metadata.get('collected') is True and material['kind'] == 'news':
        if metadata.get('text_kind') == 'summary':
            return 'hold', 'collected_full_text_required'
        return 'deliver', 'explicit_collection'
    focus_ids = {item['id'] for item in packet['focus']}
    if not judgment.get('focus_ids'):
        return 'skip', 'outside_enabled_focus'
    if not set(judgment['focus_ids']).issubset(focus_ids):
        return 'hold', 'unregistered_focus'
    if judgment['status'] == 'insufficient':
        return 'hold', 'insufficient_evidence'
    if judgment['status'] == 'no_value':
        return 'skip', 'no_long_term_increment'
    if judgment['status'] != 'valuable':
        return 'hold', 'unknown_judgment'
    allowed = RESEARCH_VALUES if material['kind'] == 'research' else NEWS_VALUES
    if judgment.get('value_kind') not in allowed:
        return 'hold', 'value_kind_invalid'
    error = evidence_error(material, judgment)
    if error:
        return 'hold', error
    return 'deliver', 'valuable_increment'


def publish_material(root, material):
    """Collection is additive state, independent of an immutable source version."""
    prior = existing(root, {key:material[key] for key in ('id','version')})
    if prior:
        def without_retention(item):
            value = dict(item)
            value['metadata'] = {k:v for k,v in item.get('metadata', {}).items()
                                 if k not in {'collected', 'retention'}}
            return value
        if vault.material_text(without_retention(prior)) != vault.material_text(without_retention(material)):
            raise ValueError('source_version_collision')
    receipt = vault.publish(root, prior or material)
    if material.get('metadata', {}).get('collected') is True:
        path = 'state/selection-collections/' + material['id'] + '--' + material['version'] + '.json'
        vault.atomic_json(vault.safe_path(root, path), dict(id=material['id'],version=material['version'],
            collected=True,retention='permanent',source=receipt['path']))
    return receipt


def screen(root, packet):
    """A retry verifies actual files; recorded delivery is never treated as proof."""
    root = isolated_root(root)
    if packet['policy_version'] != POLICY_VERSION:
        raise ValueError('policy_version_mismatch')
    if not source_enabled(root, packet['material'].get('kind')):
        return dict(outcome='skip', reason='source_scope_disabled', deliveries=[],
                    dependencies=[], source_relations=[])
    identity = vault.sha(json.dumps(packet, ensure_ascii=False, sort_keys=True))
    result = dict(packet_hash=identity, policy_version=POLICY_VERSION,
                  id=packet['material']['id'], version=packet['material']['version'],
                  judgment=packet['judgment'], deliveries=[], dependencies=[],
                  source_relations=[])
    material = packet['material']
    try:
        if packet['focus'] != vault.load(root, 'selection-focus.json')['focus']:
            raise ValueError('enabled_focus_changed')
        outcome, reason = assess(packet)
        relation = packet['judgment'].get('source_relation')
        if outcome == 'deliver':
            relation_error = source_relation_error(root, material, packet['judgment'])
            if relation_error:
                outcome, reason = 'hold', relation_error
        # Corrections and withdrawals of already delivered evidence must follow it,
        # including when the topic has since left the active focus list.
        if material.get('status') == 'succeeded' and material.get('kind') == 'notice':
            validate_material(material)
            notice = material.get('metadata', {}).get('notice_type')
            if notice in {'correction', 'withdrawal'}:
                if not material['references']:
                    outcome, reason = 'hold', 'changed_source_version_required'
                elif (material.get('metadata', {}).get('source_id')
                      and packet['judgment'].get('reason', '').strip()
                      and any(existing(root, ref) for ref in material['references'])):
                    if (packet['judgment']['status'] != 'valuable'
                            or packet['judgment'].get('value_kind') != 'correction'
                            or evidence_error(material, packet['judgment'])):
                        outcome, reason = 'hold', 'notice_evidence_required'
                    else:
                        outcome, reason = 'deliver', 'follow_previously_delivered_version'
        result.update(outcome=outcome, reason=reason)
        if outcome == 'deliver' and material['kind'] == 'research':
            if not material['references']:
                result.update(outcome='hold', reason='research_source_version_required')
            dependencies = []
            for ref in material['references']:
                prior = existing(root, ref)
                candidates = [m for m in packet.get('source_materials', [])
                              if all(m.get(k) == v for k, v in ref.items())]
                if len(candidates) > 1:
                    raise ValueError('ambiguous_source_version')
                source = candidates[0] if candidates else prior
                if source is None:
                    result.update(outcome='hold', reason='exact_research_source_missing')
                    break
                validate_material(source)
                if source['kind'] != 'news' or not source.get('metadata', {}).get('source_id'):
                    result.update(outcome='hold', reason='research_news_source_required')
                    break
                if prior and candidates and prior['body'] != source['body']:
                    raise ValueError('source_version_collision')
                dependencies.append(source)
            # Validate the entire dependency set before publishing any of it.
            if result['outcome'] == 'deliver':
                for source in dependencies:
                    receipt = publish_material(root, source)
                    result['dependencies'].append(dict(id=source['id'], version=source['version'],
                        reason='research_basis_completion', receipt=receipt))
        if result['outcome'] == 'deliver':
            result['deliveries'].append(publish_material(root, material))
            if relation is not None:
                result['source_relations'].append(
                    record_source_relation(root, material, relation))
    except (ValueError, KeyError, TypeError, OSError) as error:
        # Partial publications stay individually visible and can be safely retried.
        result.update(outcome='hold', reason='validation_or_delivery_failed', error=str(error))
    record = '分区/Serendipity/筛选记录/' + identity
    if not vault.safe_path(root, record + '.input.json').exists():
        vault.atomic_json(vault.safe_path(root, record + '.input.json'), packet)
    receipt_hash = vault.sha(json.dumps(result, ensure_ascii=False, sort_keys=True))
    vault.atomic_json(vault.safe_path(root, record + '--' + receipt_hash + '.json'), result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('packet', type=Path)
    args = parser.parse_args()
    print(json.dumps(screen(args.root, json.loads(args.packet.read_text(encoding='utf-8'))),
                     ensure_ascii=False, indent=2))

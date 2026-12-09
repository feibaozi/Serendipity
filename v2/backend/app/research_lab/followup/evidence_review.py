"""Read-only review of a trusted scope and its separately sourced projections."""
from .review_projections import branch_delivery, episode_boundary


def review(project, version, references, records, required_units=()):
    def result(action, reason):
        return dict(action=action, reason=reason, project=project, version=version,
                    sources=dict(references), question_resolved=False, authorized_to_execute=False)

    roles = set(references)
    if not project or not version or roles not in (
            {'question'}, {'question', 'confirmed_answer'}, {'minimum', 'observed'},
            {'material_requirements', 'material_inventory'}, {'episode_rule', 'boundary_receipt'},
            {'delivery_scope', 'delivery_evidence'}):
        return result('review_inputs', 'invalid_scope')
    if roles != set(records) or not all(references.values()) or len(set(references.values())) != len(roles):
        return result('review_inputs', 'missing_or_ambiguous_source')
    values = {}
    for role, ref in references.items():
        row = records[role]
        if not isinstance(row, dict) or (row.get('project'), row.get('version'), row.get('ref')) != (project, version, ref):
            return result('review_inputs', 'source_or_version_changed')
        values[role] = row.get('value')
    if 'episode_rule' in roles:
        return result(*episode_boundary(values['episode_rule'], values['boundary_receipt']))
    if 'delivery_scope' in roles:
        return result(*branch_delivery(values['delivery_scope'], values['delivery_evidence']))
    if 'material_requirements' in roles:
        action, checks = _material_status(values['material_requirements'], values['material_inventory'],
                                          required_units)
        return result(action, checks)
    if 'question' in roles:
        if not all(isinstance(v, str) and v.strip() for v in values.values()):
            return result('review_inputs', 'missing_text')
        return result('review_method' if 'confirmed_answer' in roles else 'ask_user', values)
    limits, counts = values['minimum'], values['observed']
    if (not isinstance(limits, dict) or not isinstance(counts, dict) or not limits
            or not isinstance(required_units, tuple)
            or not all(isinstance(k, str) and k.strip() for k in required_units)
            or limits.keys() != set(required_units) or limits.keys() != counts.keys()
            or any(type(v) is not int or v < 0 for m in (limits, counts) for v in m.values())):
        return result('review_inputs', 'incomplete_counts')
    checks = {key: dict(observed=counts[key], minimum=n, passed=counts[key] >= n)
              for key, n in limits.items()}
    return result('review_method' if all(c['passed'] for c in checks.values())
                  else 'stop_insufficient_sample', checks)


def _material_status(requirements, inventory, required_units):
    """Evaluate attested amounts only. No clock, filesystem probe or scheduler."""
    if (not isinstance(required_units, tuple) or not required_units
            or not all(isinstance(k, str) and k.strip() for k in required_units)
            or not isinstance(requirements, dict) or requirements.keys() != set(required_units)
            or not isinstance(inventory, dict) or inventory.keys() - requirements.keys()):
        return 'review_inputs', 'invalid_material_scope'
    checks = {}
    for key, spec in requirements.items():
        if (not isinstance(spec, dict) or type(spec.get('minimum')) is not int or spec['minimum'] < 1
                or not all(isinstance(spec.get(k), str) and spec[k].strip() for k in ('scope', 'trigger'))):
            return 'review_inputs', 'invalid_material_requirement'
        row = inventory.get(key)
        check = dict(spec, observed=None, status='unverified')
        if row is not None:
            if (not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                    for k in ('scope', 'receipt')) or type(row.get('count')) is not int or row['count'] < 0):
                return 'review_inputs', 'invalid_material_evidence'
            check.update(receipt=row['receipt'], evidence_scope=row['scope'])
            if row['scope'] != spec['scope']:
                check['status'] = 'scope_mismatch'
            else:
                check.update(observed=row['count'], status='ready' if row['count'] >= spec['minimum']
                             else 'insufficient')
        checks[key] = check
    return ('review_admission' if all(c['status'] == 'ready' for c in checks.values())
            else 'wait_for_material'), checks

"""Frozen, informational citation purposes for data primary tasks and their repairs.

The index describes provenance, never supplies observations or selects evidence.
Old dispatches/origins without this protocol keep their exact original wire.
"""
from copy import deepcopy

from .planning import canonical

VERSION = 'data_reference_purposes_v1'
INSTRUCTION = (
    '\nreference_purposes 是当前有权材料的引用用途索引，不是新增证据。'
    'observation_allowed=true 仅说明来源种类允许支撑 observed，不证明你的具体观测成立；仍须读材料核实。'
    'false 的材料可据内容用于 limits 或设计说明，不得放进有 observed 时的顶层 refs。'
    '目录、字段说明、合成样例、能力和方法说明不因被引用或同事转述变成行情观测。'
    '没有足够观测依据时可据实填 observed=null、refs=[]，在 limits 中说明已知与缺口。'
)


def capture(db, version, materials, *, prior=None, sources=None, notebook=None):
    from . import team_consultation as peers, team_workspace as workspace, team_dispatch as team
    sources = sources or {}
    previous = (prior or {}).get('references', {})
    if prior is not None:
        require_snapshot(prior, {ref: materials[ref] for ref in previous})
    static = {ref for ref in materials if ref not in previous and ref not in sources
              and not ref.startswith((*workspace.DYNAMIC_SOURCE_PREFIXES, 'supplement/'))}
    # One notebook for all newly exposed static refs; a frozen index is reused on
    # tool continuations, so paid/known wire reconstruction does not reclassify it.
    if static and notebook is None:
        notebook = workspace.view(db, team.status(db, version)['notebook'])
    entries = {}
    for ref in sorted(materials):
        if ref.startswith('submission:'):
            from . import team_submission_source
            source = team_submission_source.require_source(db, version, ref)
            if source['event']['value'] != materials[ref]:
                raise ValueError('public submission reference differs from its exact version')
            entries[ref] = dict(source_kinds=['published_submission_opinion'], observation_allowed=False)
            continue
        if ref in previous:
            entries[ref] = deepcopy(previous[ref])
            continue
        if ref in static:
            kinds = [peers.static_evidence_kind(notebook, ref)]
        elif ref in sources and sources[ref].get('evidence_kind') not in (None, 'material_reference'):
            kinds = [sources[ref]['evidence_kind']]
        else:
            kinds = sorted(set(peers.evidence_roots(db, version, ref).values()))
        entries[ref] = dict(source_kinds=kinds, observation_allowed=bool(kinds) and
                            all(kind == 'availability_evidence' for kind in kinds))
    return dict(protocol=VERSION, references=entries)


def require_snapshot(value, materials):
    """Verify frozen projection integrity, without reclassifying historical sources."""
    if (not isinstance(value, dict) or set(value) != {'protocol', 'references'}
            or value['protocol'] != VERSION or not isinstance(value['references'], dict)
            or value['references'].keys() != materials.keys()):
        raise ValueError('data reference purposes differ from their exact material scope')
    for ref, entry in value['references'].items():
        if (not isinstance(entry, dict) or set(entry) != {'source_kinds', 'observation_allowed'}
                or not isinstance(entry['source_kinds'], list)
                or any(not isinstance(kind, str) or not kind for kind in entry['source_kinds'])
                or entry['source_kinds'] != sorted(set(entry['source_kinds']))
                or type(entry['observation_allowed']) is not bool
                or entry['observation_allowed'] != (bool(entry['source_kinds']) and
                    all(kind == 'availability_evidence' for kind in entry['source_kinds']))):
            raise ValueError('invalid frozen data reference purpose')
    return deepcopy(value)


def project_messages(wire, value, materials):
    snapshot = require_snapshot(value, materials)
    import json
    result = deepcopy(wire)
    body = json.loads(result[1]['content'])
    body['reference_purposes'] = snapshot
    result[1]['content'] = canonical(body)
    result[0]['content'] += INSTRUCTION
    return result

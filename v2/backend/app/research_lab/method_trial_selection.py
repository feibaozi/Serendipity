"""Show exact tested versions in a newly built method completion contract."""
from copy import deepcopy
import json
import re

from .planning import seal
from .specialist_pilot import ResearchDesign


PROTOCOL = 'method_trial_selection_v1'


def choices(materials):
    """Read only capability-bearing trial results from a verified visible scope."""
    selected = []
    for ref, value in sorted(materials.items()):
        if not re.fullmatch(r'prototype:[a-f0-9]{64}', ref):
            continue
        result = json.loads(value)
        if not isinstance(result, dict) or 'selection_contract' not in result:
            continue
        if result['selection_contract'] != PROTOCOL:
            raise ValueError('unknown method trial selection contract')
        if (result.get('operation') != 'prototype_run' or result.get('status') != 'matched'
                or result.get('actual_output') is None or not result.get('execution')
                or result.get('sample_scope') != 'synthetic_only'
                or result.get('formal_execution_authorized') is not False):
            raise ValueError('tested method selection requires an executed matched synthetic result')
        design = ResearchDesign.model_validate(result['tested_method_design']).model_dump()
        version = seal(design)
        if (design != result['tested_method_design'] or result.get('method_version') != version
                or set(design['evidence_refs']) - set(materials)):
            raise ValueError('tested method selection differs from its visible design and version')
        selected.append(dict(trial_ref=ref, method_version=version, method_design=design))
    return selected


def apply(schema, materials):
    """Pair recommendations with known versions while preserving role decisions.

    The caller binds the returned schema into its new packet identity. Archived
    packets without new trial metadata retain their original schema.
    """
    selected = choices(materials)
    if not selected:
        return schema
    result = deepcopy(schema)
    direct = result['oneOf'][0]
    if 'validation' not in direct.get('properties', {}):
        return schema
    constraints = direct.setdefault('allOf', [])
    for trial in selected:
        constraints.append(dict(
            **{'if': dict(required=['validation'], properties=dict(validation=dict(
                type='object', required=['trial_ref'],
                properties=dict(trial_ref=dict(const=trial['trial_ref'])))))},
            then=dict(required=['research_design'], properties=dict(
                research_design=dict(const=trial['method_design']),
                validation=dict(required=['method_version'], properties=dict(
                    method_version=dict(const=trial['method_version'])))))))
    # Existing visible trials keep their runtime checks. New choices are pairs.
    result['description'] = (
        result.get('description', '') +
        ' Validation identifies an actual tested design. For a listed trial use its exact '
        'method_version and research_design. Put new findings in finding/reason/refs. '
        'To change the design, continue the task and test that version first.'
    ).strip()
    return result

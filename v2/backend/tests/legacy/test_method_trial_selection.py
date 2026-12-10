from copy import deepcopy
import json

import jsonschema
import pytest

from app.research_lab import method_trial_selection as selection
from app.research_lab.planning import seal
from app.research_lab.specialist_pilot import MethodValidation, ResearchDesign


def example():
    design = dict(evidence_refs=['dataset'], steps=['Role selected operation.'],
                  output='Role selected output.', stop='Role selected stop.', execution=None)
    ref = 'prototype:' + 'a' * 64
    receipt = dict(operation='prototype_run', status='matched', actual_output={'rows': []},
                   execution={'kind': 'executed'}, sample_scope='synthetic_only',
                   formal_execution_authorized=False, tested_method_design=design,
                   selection_contract=selection.PROTOCOL,
                   method_version=seal(design))
    validation = MethodValidation.model_json_schema()
    research = ResearchDesign.model_json_schema()
    definitions = research.pop('$defs', {})
    definitions.update(MethodValidation=validation, ResearchDesign=research)
    schema = dict(
        **{'$defs': definitions},
        oneOf=[dict(type='object', required=['disposition'], additionalProperties=False,
                    properties=dict(disposition=dict(enum=['design', 'partial']),
                        validation=dict(anyOf=[{'$ref': '#/$defs/MethodValidation'}, dict(type='null')]),
                        research_design=dict(anyOf=[{'$ref': '#/$defs/ResearchDesign'}, dict(type='null')]))),
               dict(type='object', required=['task_progress'], additionalProperties=False,
                    properties=dict(task_progress=dict(type='object')))])
    materials = dict(dataset='metadata', **{ref: json.dumps(receipt)})
    raw = dict(disposition='design', research_design=design,
               validation=dict(method_version=seal(design), trial_ref=ref, finding='Role judgment.'))
    return schema, materials, raw


def test_selected_new_trial_constrains_exact_version_and_design():
    schema, materials, raw = example()
    before = deepcopy(schema)
    bound = selection.apply(schema, materials)
    jsonschema.Draft202012Validator.check_schema(bound)
    jsonschema.validate(raw, bound)
    assert schema == before
    raw['validation']['method_version'] = 'b' * 64
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(raw, bound)
    raw['validation']['method_version'] = seal(raw['research_design'])
    raw['research_design']['output'] = 'A different chosen design requires another trial.'
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(raw, bound)


def test_multiple_matching_trials_keep_their_own_exact_design_pairings():
    schema, materials, raw = example()
    first_ref = next(key for key in materials if key.startswith('prototype:'))
    first_design = deepcopy(raw['research_design'])
    second_ref = 'prototype:' + 'b' * 64
    second_design = dict(first_design, output='Second independently tested output.')
    second_receipt = dict(json.loads(materials[first_ref]), tested_method_design=second_design,
                          method_version=seal(second_design))
    materials[second_ref] = json.dumps(second_receipt)

    bound = selection.apply(schema, materials)
    jsonschema.Draft202012Validator.check_schema(bound)
    pairings = bound['oneOf'][0]['allOf']
    for ref, design in ((first_ref, first_design), (second_ref, second_design)):
        pairing, = [item for item in pairings if item.get('if', {}).get('properties', {}).get(
            'validation', {}).get('properties', {}).get('trial_ref', {}).get('const') == ref]
        assert pairing['then']['properties']['research_design']['const'] == design
        assert pairing['then']['properties']['validation']['properties']['method_version']['const'] == seal(design)

    raw['validation']['trial_ref'] = second_ref
    raw['validation']['method_version'] = seal(second_design)
    raw['research_design'] = second_design
    jsonschema.validate(raw, bound)


def test_partial_and_continue_remain_role_choices():
    schema, materials, raw = example()
    bound = selection.apply(schema, materials)
    jsonschema.validate(dict(disposition='partial', validation=None, research_design=None), bound)
    jsonschema.validate(dict(task_progress={}), bound)
    raw['validation']['finding'] = 'Role freely changes interpretation and limits.'
    jsonschema.validate(raw, bound)


def test_archived_receipts_and_schemas_keep_original_contract():
    schema, materials, _ = example()
    ref = next(key for key in materials if key.startswith('prototype:'))
    value = json.loads(materials[ref])
    value.pop('selection_contract')
    materials[ref] = json.dumps(value)
    assert selection.apply(schema, materials) is schema

    value['selection_contract'] = 'unknown_contract'
    materials[ref] = json.dumps(value)
    with pytest.raises(ValueError, match='unknown'):
        selection.apply(schema, materials)


def test_substituted_metadata_cannot_create_a_selection():
    schema, materials, _ = example()
    ref = next(key for key in materials if key.startswith('prototype:'))
    value = json.loads(materials[ref])
    value['method_version'] = 'b' * 64
    materials[ref] = json.dumps(value)
    with pytest.raises(ValueError, match='visible design'):
        selection.apply(schema, materials)

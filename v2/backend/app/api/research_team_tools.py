"""Local tool turns under an existing dispatched role, not a second queue."""
from contextlib import closing, ExitStack
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import json
import re
import sqlite3

from pydantic import ValidationError

from app.research_lab import chain_budget, intraday_catalogue, intraday_reads, specialist_rounds, team_dispatch
from app.research_lab.planning import canonical, seal
from app.research_lab.library_batch import RepairRequired as BatchRepairRequired
from app.research_lab.specialist_pilot import INTRADAY_ROLE_OPERATIONS, CATALOGUE_OPERATIONS
from . import research_team_round as review


@dataclass(frozen=True, slots=True)
class _MaterialLookupProof:
    result: dict
    dispatch_row: dict
    authorization_row: dict


@dataclass(frozen=True, slots=True)
class _ToolSourceProof:
    event: dict
    notebook_version: str
    lookup: _MaterialLookupProof | None


PROTOTYPE_OPS = {'prototype_capabilities', 'prototype_run', 'prototype_define'}
MATERIAL_LOOKUP = 'material_lookup'
CATALOGUE_DISCOVER = 'catalogue_discover'
CATALOGUE_OPS = set(CATALOGUE_OPERATIONS)
QUALIFICATION_DIAGNOSTICS = {
    'integer date keys require an explicit unit and timezone transform': 'timestamp_transform_required',
    'timestamp values cannot automatically establish a trading date': 'trading_date_unestablished',
    'qualification requires scalar snapshot fields': 'scalar_fields_required',
    'selected profile field is absent from registered snapshot': 'snapshot_field_absent',
}
KEY_DIAGNOSTIC_ERRORS = {
    'current library candidate required': 'candidate_version_unavailable',
    'selected fields are outside library metadata fields': 'key_column_unavailable',
    'selected profile field is absent from registered snapshot': 'key_column_unavailable',
    'library candidate exceeds bounded file scope': 'partition_limit',
    'library candidate exceeds bounded partition scope': 'partition_limit',
    'library source partition differs from its .sku manifest': 'source_version_changed',
    'library source changed during key diagnostics': 'source_version_changed',
    'library candidate metadata changed': 'source_version_changed',
    'library key diagnostic source unavailable': 'key_source_unavailable',
    'invalid diagnostic parquet footer': 'key_source_unavailable',
}
LIBRARY_QUALIFICATION_REASONS = {
    'library storage outside workspace', 'library candidate exceeds bounded file scope',
    'library qualification operation required', 'selected fields are outside library metadata fields',
    'library source changed during qualification', 'library source changed since qualification',
    'library candidate metadata changed', 'library source partition differs from its .sku manifest',
    'library metadata manifest root invalid', 'library metadata manifest file invalid', 'library metadata manifest changed',
    'current library candidate required',
    'library action identity invalid', 'library action context required',
    'library action context differs from request scope', 'library action storage outside workspace',
    'library action manifest integrity or scope changed', 'library action request changed',
    'library qualification storage outside workspace', 'library qualification original conflicts with action',
    'library qualified snapshot changed', 'library action staged snapshot missing or changed',
    'library action staged snapshot changed',
}
ALLOWED = {role: PROTOTYPE_OPS.union({MATERIAL_LOOKUP}, CATALOGUE_OPS, INTRADAY_ROLE_OPERATIONS.get(role, ())) for role in team_dispatch.TARGET}
TOOL_RECEIPT_WIRE_PROTOCOL = 'tool_receipt_reference_v1'


def _receipt_reference(materials, item, seen):
    """Reference only an identical, source-bound result already shown as material."""
    binding = item.get('result_binding')
    if (not isinstance(binding, str) or re.fullmatch(r'[a-f0-9]{64}', binding) is None
            or item['ref'] != source_ref(item['request']['intent'], binding)):
        raise ValueError('tool receipt reference differs from its actual result identity')
    operation = item['result'].get('operation')
    if operation is not None and operation != item['request']['intent']['op']:
        raise ValueError('tool receipt reference has conflicting operation identity')
    identity = canonical(dict(request=item['request'], result=item['result']))
    if item['ref'] in seen and seen[item['ref']] != identity:
        raise ValueError('tool receipt reference has conflicting result or request identity')
    seen[item['ref']] = identity
    if item['ref'] not in materials:
        return None
    value = materials[item['ref']]
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as error:
            raise ValueError('tool receipt reference has conflicting material content') from error
    if canonical(value) != canonical(item['result']):
        raise ValueError('tool receipt reference has conflicting material content')
    return dict(local_tool_receipt_ref=item['ref'], result_hash=seal(item['result']))


class _SyntheticAuthorizationUnavailable(ValueError):
    """A permission failure that must never be presented as malformed sample data."""


def evidence_kind(intent, result):
    """Classify a trusted operation result, never a model's asserted source kind."""
    if intent['op'] in (MATERIAL_LOOKUP, 'library_metadata') and result.get('status') == 'available':
        return 'material_reference'
    if intent['op'] == 'prototype_run':
        return 'synthetic_prototype'
    if intent['op'] in ('prototype_capabilities', 'prototype_define') or result.get('status') in (
            'rejected', 'unknown', 'missing', 'not_selected', 'unsupported_operation'):
        return 'capability_diagnostic'
    if intent['op'] == 'preview_recipe':
        return 'design_preview'
    return 'availability_evidence'


def source_ref(intent, result_binding):
    return ('prototype:' if intent['op'] == 'prototype_run' else 'tool:') + result_binding


def instructions(role, *, intraday_selected=None, material_lookup=False, offered_operations=None):
    from .research_internal_check import operation_schema

    shared = sorted(ALLOWED[role] & {"lookup_industry_index", "members", "minute_window",
                                    "trade_window", "trade_candidates", "listing_lookup"})
    if offered_operations is not None:
        shared = sorted(set(shared) & set(offered_operations))
    common = (" Use existing evidence before requesting data. A read receipt is evidence about availability, "
              "not a research result; empty does not mean zero effect. Keep unknown coverage explicit. "
              "execution_authorized=false and method_admitted=false deny study execution, not authorized "
              "local read-only checks. rows_read=0 describes the initial catalogue, not a missing partition. "
              "If an unresolved data question can be answered by a permitted read, request the tool before "
              "reporting that evidence as unavailable; do not wait for a human to paste rows. "
              "Correct ordinary parameter errors within the same intent; report substantive scope changes. "
              "Never ask for raw rows, paths, script execution, or external transfer.")
    lookup_help = (" You may request {tool_request:{op:material_lookup,ref:authorized_material_ref}} "
        "to read one named material in this task's frozen owner authorization directory. "
        "A directory entry does not grant new external transfer or formal computation permission. "
        "Cite the returned tool reference with the original material's limitations; this is not a new observation. ")
    prototype_help = ((lookup_help if material_lookup else "") +
        ' You may request {tool_request:{op:catalogue_discover}} to discover all registered local research sources. '
        'This does not require a selected dataset or a leader-enumerated material reference. '
        'The receipt contains metadata only; declared coverage is not observed data and discovery does not select a source. '
        'Local research permission and permission to transfer source contents are separate. '
        'Use catalogue_inspect with dataset_id to verify the actual snapshot footer locally. '
        'Use catalogue_profile with named key fields, fields, objects and date range for bounded local qualification '
        '(coverage, nulls and duplicate keys). It returns no observation values; partial scans are explicitly marked. '
        'Then explicitly choose inspected versions with catalogue_adopt, inspect_refs and a reason. '
        'Adoption records your choice without changing source permissions or authorizing formal computation. '
        + ('Use library_metadata with a short query and optional group, series, frequency, update-frequency or date-range facets to search the current local library; '
           'results are a small page, and you can send its candidate_id to read one candidate detail. '
           'This catalogue refreshes from the registered source dictionary and .sku manifests; it does not read market rows. '
           'Manifest date ranges are hints, not observed coverage, and search does not select or register a source. '
           'Library research discovery and ordinary local qualification use existing purpose authorization, '
           'not per-source user approval; actual source access restrictions remain. Formal study statistics '
           'and raw external transfer require their own explicit permission. '
           'Select candidate_id, symbol_field, date_field, fields, symbols and start/end for library_qualify. '
           'When a key format is unclear, library_key_diagnostics accepts candidate_id, symbol_field, '
           'date_field and start/end to inspect a bounded sample of only those key columns. '
           'It reports anonymous shapes and storage types. You decide whether the evidence supports '
           'a different query, further consultation or stopping; integer width alone establishes no timestamp unit. '
           'It locally checks bounded coverage, nulls and duplicate keys, not research effects; incomplete is explicit. '
           'After a paused batch result, use library_batch_control with its public batch_ref and your business decision; the platform supplies technical identities. '
           'For explicit author-designed parts, library_batch accepts one shared source, bounded parts, adoption '
           'thresholds and explicit empty/partial/condition/error policies; the service continues without a model per part. '
           'Its counts are actual stages, never deduplicated effective observations. '
           'With a complete qualification receipt, use library_register with qualification_ref and a reason '
           'to create the selected local snapshot, then catalogue_inspect and catalogue_adopt. '
           'Unknown units, calendar and availability-time semantics remain unknown; never infer them from values. '
           if 'library_metadata' in CATALOGUE_OPS else '') +
        'Catalogue operation schemas: ' + canonical({op: operation_schema(op) for op in sorted(CATALOGUE_OPS)}) +
        " Within your assigned task you may use {tool_request:{op:prototype_capabilities}} "
        "to discover typed synthetic operations, then {tool_request:{op:prototype_run,prototype:PrototypeSpec}}. "
        "Design your own inline synthetic sample and expectation using the returned schema; no files, "
        "URLs, generated code or formal data imports. Cite prototype refs only for sample behavior or "
        "method design, never as observed research data or formal input. A match verifies this sample "
        "against your expectation only. Unsupported operations preserve a design requiring new capability. ")
    if intraday_selected is False and role in ('data', 'method'):
        return ('This task has no assigned intraday catalogue. Discover registered sources with catalogue_discover '
                'and use the controlled synthetic tools described below. ' + prototype_help)
    if role not in ('data', 'method'):
        return ('Return normal role JSON, or exactly one tool_request as described here. ' + prototype_help)
    return ("For your assigned and cited intraday catalogue, return your normal role JSON, OR exactly "
            "{\"tool_request\":{\"op\":\"operation\",...}} with the flat operation inside. "
            "Do not wrap the operation in intent or add purpose. Permitted operations: "
            + ("{op:discover}; {op:discover,table,partition}; {op:inspect,result_ref}; "
               "{op:preview_recipe,recipe:{operations:[one of {op:paired_returns,result_refs,anchor,peers,"
               "minimum_coverage} or {op:ordered_paired_returns,earlier_refs,later_refs,anchor,peers,minimum_coverage}, "
               "followed by optional {op:peer_aggregate,metric,denominator}]}}. "
               "Ordered windows use the same instruments and cannot overlap or imply causality. "
               "The formal method catalogue governs executable methods, not review-only recipe previews. "
               "Use discover to inspect preview_capabilities and the dependency's actual window scopes. "
               "Metrics: median_return_pct or falling_share; denominator: valid_pairs. "
               "Discover returns minute receipt references from an explicitly assigned data dependency. "
               "A recipe preview is not an observed result or execution authority. "
               if role == "method" else
               "{op:discover}; {op:discover,table,partition}; {op:inspect,result_ref}; "
               "{op:members,day,industry}; {op:minute_window,table,day,start,end,symbols}; "
               "{op:trade_window,day,start,end,codes} only for selected trades partitions; six-digit native "
               "stock codes, counts only, no verified direction or turnover. "
               "If codes are not known, {op:trade_candidates,day,start,end} with a registered calendar day "
               "finds a small list of observed native codes; not a representative sample. "
               "{op:listing_lookup,day,code} requires a selected listing directory and registered day; "
               "corroborates listing only, not tick exchange. "
               "{op:lookup_industry_index,query} only if industry_directory is selected. "
               "A candidate is not a confirmed quote symbol or evidence of coverage. ")
            + "day YYYY-MM-DD; times HH:MM in Asia/Shanghai, end exclusive, within one session. "
            "Continue when new evidence or a different approach can change the next decision." + common
            + " Shared operation schemas: " + canonical({op: operation_schema(op) for op in shared})
            + prototype_help)


def _issued_schema(sent):
    """Read the schema actually issued to this task, not today's registry."""
    if sent['request']['kind'] == 'assistance':
        return sent['peer_packet']['schema']
    if sent['role'] == 'method':
        return sent['method_packet']['schema']
    marker = '\n严格按 JSON Schema 只返回一个 JSON 对象：'
    system = sent['request']['messages'][0]['content']
    if marker not in system:
        raise ValueError('issued role schema unavailable')
    return json.JSONDecoder().raw_decode(system.split(marker, 1)[1])[0]


def _schema_actions(schema):
    return next((branch['properties']['tool_request']['oneOf'] for branch in schema.get('oneOf', [])
                 if 'tool_request' in branch.get('properties', {})), [])


def completion_packet(db, version, sent, turn, *, start_turn=0):
    """Rebuild the role parser with exactly the safe evidence exposed by this tool turn."""
    scope = consumed_sources(db, version, sent['task_id'], sent['request']['binding'], turn,
                             start_turn=start_turn)
    return _completion_packet(db, version, sent, scope)


def _completion_packet(db, version, sent, scope):
    """Project supplied task facts; this pure stage does not prove their authority."""
    from app.research_lab import specialist_advice, specialist_pilot, team_workspace_roles
    role = sent['role']
    if sent['request']['kind'] == 'assistance':
        base = sent['peer_packet']
    elif role == 'method':
        base = sent['method_packet']
    else:
        base, _ = team_workspace_roles._packet(db, sent['task'], (), None)
    base = team_workspace_roles._issued_packet(sent['task'], base, sent)
    inputs = deepcopy(base['inputs'])
    task = inputs['task'] if role == 'method' and base.get('kind') != 'assistance' else inputs
    task['materials'].update({ref: source['value'] for ref, source in scope.items()})
    reference_purposes = None
    if role == 'data' and sent['request']['kind'] == 'primary' and 'reference_purposes' in sent['request']:
        from app.research_lab.data_reference_purposes import capture
        reference_purposes = capture(db, version, task['materials'],
                                    prior=sent['request']['reference_purposes'], sources=scope)
    def issued_catalogue_contract(fresh):
        fresh = specialist_pilot.bind_issued_actions(base, fresh)
        # Static catalogue actions belong to the actual issued contract. Task
        # prototype capabilities may still grow from their own tool receipts.
        original = {item.get('properties', {}).get('op', {}).get('const') for item in _schema_actions(base['schema'])}
        choices = _schema_actions(fresh['schema'])
        choices[:] = [item for item in choices if item.get('properties', {}).get('op', {}).get('const')
                      not in CATALOGUE_OPS or item.get('properties', {}).get('op', {}).get('const') in original]
        fresh['binding'] = seal({key:value for key,value in fresh.items() if key != 'binding'})
        return fresh
    if base.get('kind') == 'assistance':
        return issued_catalogue_contract(specialist_pilot.peer_packet(role, inputs, trial_binding_protocol=base.get('trial_binding_protocol'),
                                           peer_request_protocol=base.get('peer_request_protocol'), progress_protocol=base.get('progress_protocol')))
    if role == 'method' and inputs.get('method_task_contract') is not None:
        # A task's design contract is independent of its initially selected
        # materials. Only evidence choices grow after a verified tool receipt.
        inputs['role_design_refs'] = sorted((set(task['materials']) - {'_question'}) | set(scope))
    elif role == 'method' and 'role_design_refs' in inputs:
        inputs['role_design_refs'] = sorted(set(inputs['role_design_refs']) | set(scope))
    if role in ('data', 'method'):
        return issued_catalogue_contract(specialist_pilot.packet(role, inputs, trial_binding_protocol=base.get('trial_binding_protocol'),
                                      confirmed_research_context=base.get('confirmed_research_context'),
                                      peer_request_protocol=base.get('peer_request_protocol'), progress_protocol=base.get('progress_protocol'),
                                      reference_purposes=reference_purposes))
    return issued_catalogue_contract(specialist_advice.prepare(role, inputs, peer_request_protocol=base.get('peer_request_protocol'), progress_protocol=base.get('progress_protocol')))


def freeze_instructions(role, packet):
    """Capture tool help once at the normal durable dispatch boundary."""
    inputs = json.loads(packet['messages'][1]['content'])
    task_inputs = inputs.get('task', inputs)
    materials = task_inputs.get('materials', {})
    from .research_metadata_jobs import effective_dispatch_policy
    from app.research_lab.specialist_pilot import METADATA_SEARCH_GUIDANCE, tool_operation_selection, frozen_note_assignment
    contract = inputs.get('method_task_contract')
    if contract is not None:
        from app.research_lab.method_validation import require_contract
        require_contract(contract)
    scoped = (effective_dispatch_policy(materials) in chain_budget.SCOPED_TRIAL_DISPATCH_POLICIES
              or contract is not None)
    help_text = instructions(role, intraday_selected='intraday_catalogue' in materials if scoped else None,
                             material_lookup=True,
                             offered_operations=tool_operation_selection(role,materials,method_validation=contract is not None)['operations'])
    help_text = ('Source discovery has two scopes. library_metadata lists or searches the configured '
                 'source library, including candidates without local registration. catalogue_discover '
                 'lists registered local snapshots. Each search result describes its request scope. '
                 'Within this task you may request the offered local read-only operations; each operation '
                 'checks current source permissions before reading. formal_execution_authorized controls '
                 'formal research computation. Local qualification and key diagnostics have separate '
                   'research-purpose authorization. reference_purposes.observation_allowed describes '
                   'citation use, not access permission. Metadata marked false may still be used to '
                   'discover and choose candidates and construct requests for offered tools within '
                   'the assignment; those requests check current permissions independently. Such metadata '
                   'does not establish observed rows, verified coverage or field semantics.\n' + help_text)
    assignment = frozen_note_assignment(task_inputs.get('minimum_delivery'))
    if assignment.get('goal') and assignment.get('completion_criteria'):
        help_text = ('当前负责人的派工原文：' + canonical({key: assignment[key] for key in ('goal', 'completion_criteria')})
                     + '\n本单是角色工作任务。原题定义整体目标；随附旧材料只证明各自已核范围，不能代替本次派工。'
                       '在职责与现行许可内，可自主请求已提供的受控工具、咨询同事，或有依据地上报受阻。'
                       '“不执行”不禁止获准的本地核查；正式研究计算、越权动作和结项仍须另经相应关口。\n'
                     + help_text)
    help_text += METADATA_SEARCH_GUIDANCE
    if 'library_qualify' in ALLOWED[role]:
        help_text += (' For library_qualify, date_field must contain ISO YYYY-MM-DD strings or date-typed '
                      'values, or an integer key with an explicit timestamp_transform containing a supported '
                      'unix epoch unit, timezone and evidence basis. No transform is inferred from the field name. '
                      'The derived __research_date is only a local date projection; it does not verify exchange calendar, '
                      'source availability time or adjustment semantics.')
    if 'library_key_diagnostics' in ALLOWED[role]:
        help_text += (' Use library_key_diagnostics for bounded key-shape evidence when query parameters '
                      'remain uncertain. The selected window narrows declared partitions; sampled keys '
                      'do not establish filtered coverage, exchange calendar or field semantics.')
    help_text += (' 任务附件用于理解问题，refs不是数据库使用权限或来源白名单。'
                  '已授权库中的已登记快照和未登记主库候选可由角色自行发现、选择；发现不等于获准读取，实际操作仍核当前用途、源权限和撤权。'
                  '结论证据由作者自主选择，必须引用实际取得且符合该结论范围的证据。'
                  '主任务通过合同的正式交件摘要可供实际依赖任务引用；公开提交不授予底层来源读取权，不分享父附件、工具原文或私人笔记。'
                  '用户或研究定义明确限定来源时遵守该约束，不因工具可用而改题，也不要求负责人替角色逐来源批准。')
    return help_text


def messages(role, packet, history=(), *, reply_packet=None, source_packet=None):
    receipt_protocol = packet.get('tool_receipt_wire_protocol')
    if receipt_protocol not in (None, TOOL_RECEIPT_WIRE_PROTOCOL):
        raise ValueError('unknown tool receipt wire protocol')
    if history:
        if reply_packet is None:
            raise ValueError('tool continuation requires its evidence-scoped reply contract')
        protocol = packet['manifest'].get('trial_binding_protocol')
        if reply_packet.get('trial_binding_protocol') != protocol:
            raise ValueError('tool continuation trial protocol changed')
        if protocol is not None:
            from app.research_lab.specialist_pilot import TRIAL_BINDING_PROTOCOL
            if protocol != TRIAL_BINDING_PROTOCOL:
                raise ValueError('unknown trial binding protocol')
        if reply_packet.get('peer_request_protocol') != packet['manifest'].get('peer_request_protocol'):
            raise ValueError('tool continuation peer protocol changed')
        from app.research_lab.team_consultation import require_protocol
        require_protocol(packet['manifest'].get('peer_request_protocol'))
        from app.research_lab.specialist_skills import prepare_skill_messages
        wire = prepare_skill_messages(reply_packet, packet['manifest']['skills'])['messages']
    else:
        wire = [dict(m) for m in packet["messages"]]
    inputs = json.loads(wire[1]['content'])
    materials = inputs.get('task', inputs).get('materials', {})
    if 'peer_material_wire_protocol' in packet:
        from app.research_lab.peer_material_wire_projection import inputs as project_inputs, VERSION
        if packet['peer_material_wire_protocol'] != VERSION:
            raise ValueError('unknown peer material wire protocol')
        source_inputs = None
        if role == 'method':
            if history:
                source_inputs = reply_packet['inputs']
            elif source_packet is not None:
                if (source_packet.get('role') != 'method'
                        or source_packet.get('binding') != packet['manifest']['source_binding']
                        or seal({key: value for key, value in source_packet.items() if key != 'binding'}) != source_packet['binding']):
                    raise ValueError('method input source differs from its frozen packet')
                source_inputs = source_packet['inputs']
        frozen = json.loads(packet['messages'][1]['content']).get('peer_material_wire_protocol') == VERSION
        if inputs.get('peer_material_wire_protocol') != VERSION:
            inputs = project_inputs(inputs, role=role, source_inputs=source_inputs)
        if frozen and history:
            from app.research_lab.team_rejection import _current_role_context
            inputs = _current_role_context(dict(role_inputs=inputs))['role_inputs']
        wire[1]['content'] = canonical(inputs)
    if role == 'data' and 'reference_purposes' in packet:
        from app.research_lab.data_reference_purposes import project_messages
        snapshot = (reply_packet or {}).get('reference_purposes', packet['reference_purposes'])
        wire = project_messages(wire, snapshot, materials)
    from .research_metadata_jobs import effective_dispatch_policy
    method_contract = inputs.get('method_task_contract')
    if method_contract is not None:
        from app.research_lab.method_validation import require_contract
        require_contract(method_contract)
    current_policy = (effective_dispatch_policy(materials) in chain_budget.SCOPED_TRIAL_DISPATCH_POLICIES
                      or method_contract is not None)
    frozen_help = packet.get('tool_instructions')
    if frozen_help is not None and (not isinstance(frozen_help, str) or not frozen_help.strip()):
        raise ValueError('invalid frozen role tool instructions')
    wire[0]["content"] += "\n" + (frozen_help if frozen_help is not None else instructions(
        role, intraday_selected='intraday_catalogue' in materials if current_policy else None))
    if current_policy and history:
        wire[0]['content'] += (' For data replies, only availability_evidence supports observed. '
                               'A capability diagnostic, synthetic sample or design preview can support limits or design only.')
    if receipt_protocol is not None and history:
        wire[0]['content'] += (' Tool receipt wire protocol: ' + receipt_protocol + '. '
            'local_tool_receipt_ref points to the identical result already shown in materials under that source_ref; '
            'read its complete content there. Tool request identity, citation scope and evidence limitations are unchanged.')
    seen_receipts = {}
    for item in history:
        wire.append(dict(role="assistant", content=canonical({"tool_request": _wire_intent(role, item['request'])})))
        receipt = dict(source_ref=item['ref'], local_tool_receipt=item['result'])
        if receipt_protocol is not None:
            reference = _receipt_reference(materials, item, seen_receipts)
            if reference is not None:
                del receipt['local_tool_receipt']
                receipt.update(reference)
        if item['result'].get('validation_guidance') == 'exploratory_trial_v1':
            receipt['validation_guidance'] = (
                '本回件是未绑定完整方法设计的合成探索；是否实际执行以回件 execution 和 status 为准。'
                '可据实际输出修订方法、继续样例或据实上报受阻。探索产物不能直接作为 validation；'
                '推荐方法前须由你选定 method_design，并用该设计补做试跑后引用匹配产物。')
        if item['request']['intent'].get('method_design') is not None:
            receipt['method_version'] = seal(item['request']['intent']['method_design'])
            from app.research_lab.specialist_pilot import ResearchDesign
            try:
                design = ResearchDesign.model_validate(item['request']['intent']['method_design']).model_dump()
            except ValidationError:
                design = None
            if protocol is not None and design is not None and not set(design['evidence_refs']) - set(materials):
                if item['result'].get('validation_guidance') == 'exact_tested_design_v1':
                    receipt['validation_guidance'] = (
                        '交件若引用本试跑为 validation，逐字采用回件的 method_version 与试跑采用的 '
                        'research_design。把对输出的解释、新引用及局限写在 validation.finding、'
                        'reason 或交件 refs 中。若修改了 research_design 的任何字段，先用修改后的'
                        '设计做新的试跑，再引用新回件。')
        if current_policy:
            receipt['evidence_kind'] = evidence_kind(item['request']['intent'], item['result'])
        wire.append(dict(role='user', content=canonical(receipt)))
    current_design, choice_source = _latest_trial_selection(history)
    if history and protocol is not None and choice_source is not None:
        receipt = json.loads(wire[-1]['content'])
        receipt['current_method_design'] = current_design
        receipt['current_method_version'] = seal(current_design) if current_design is not None else None
        wire[-1]['content'] = canonical(receipt)
    return wire


def _wire_intent(role, request):
    """Reconstruct safe request metadata; never echo arbitrary tool JSON or purpose."""
    intent = request.get("intent")
    if not isinstance(intent, dict) or not isinstance(intent.get("op"), str) or intent["op"] not in ALLOWED[role]:
        return {"status": "invalid_operation"}
    op = intent["op"]
    projected = {"op": op}
    if op in PROTOTYPE_OPS or op == MATERIAL_LOOKUP or op in CATALOGUE_OPS:
        # Do not echo arbitrary rejected prototype JSON into a continuation.
        return projected
    patterns = {"partition": r"all|20[0-9]{2}-[0-9]{2}(?:-[0-9]{2})?",
                "day": r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", "start": r"[0-9]{2}:[0-9]{2}",
                "end": r"[0-9]{2}:[0-9]{2}", "industry": r"[0-9]{6}\.SI",
                "result_ref": r"[a-f0-9]{64}", "code": r"[0-9]{6}"}
    keys = {"discover": ("table", "partition"), "members": ("day", "industry"),
            "minute_window": ("table", "day", "start", "end", "symbols"), "inspect": ("result_ref",),
            "preview_recipe": (), "lookup_industry_index": (), "trade_window": ("day", "start", "end", "codes"),
            "trade_candidates": ("day", "start", "end"), "listing_lookup": ("day", "code")}
    for key in keys[op]:
        value = intent.get(key)
        if key == "table":
            if isinstance(value, str) and value in intraday_catalogue.TABLES:
                projected[key] = value
        elif key == "symbols":
            if isinstance(value, list) and len(value) <= 64 and all(
                isinstance(item, str) and re.fullmatch(r"[0-9]{6}\.(XSHG|XSHE)", item) for item in value
            ):
                projected[key] = value
        elif key == "codes":
            if isinstance(value, list) and len(value) <= 64 and all(
                isinstance(item, str) and re.fullmatch(r"[0-9]{6}", item) for item in value
            ):
                projected[key] = value
        elif isinstance(value, str) and re.fullmatch(patterns[key], value):
            projected[key] = value
    return projected


class RepeatedToolIntent(ValueError):
    """A returned role action exactly repeats an already resolved local tool request."""


def require_repeated_tool(db, version, task_id, binding, raw, producer):
    if set(raw) != {'tool_request'} or not isinstance(producer, dict):
        raise ValueError('tool repetition requires its exact originating turn')
    history = consumed_history(db, version, task_id, binding, producer['tool_turn'])
    prior = prior_resolved_tool(history, raw['tool_request'])
    if prior is None:
        raise ValueError('tool repetition lacks a resolved prior request')
    validate_source(db, version, prior['ref'])


def prior_resolved_tool(history, intent):
    if not isinstance(intent, dict) or intent.get('op') == 'prototype_run':
        return None
    for item in reversed(history):
        if item['request']['intent'] == intent:
            return item if item['result'].get('status') != 'unknown' else None
    return None


def consumed_history(db, version, task_id, binding, turn):
    sent = team_dispatch.dispatch_record(db, version, task_id, binding)
    if sent['role'] not in ALLOWED:
        raise ValueError('tool history is outside the original task permission')
    subject = ["role_local_tools", version, sent["role"], binding]
    rows = specialist_rounds.history(db, subject)
    if type(turn) is not int or turn < 0 or len(rows) < 2 * (turn + 1):
        raise ValueError("tool turn does not match durable journal")
    if any(rows[i]['event']['op'] != 'request' or rows[i+1]['event']['op'] != 'result'
           for i in range(0, 2*(turn+1), 2)):
        raise ValueError('tool history does not contain paired request and result events')
    return [dict(request=rows[i]['event']['request'], result=rows[i+1]['event']['result'],
                 ref=source_ref(rows[i]['event']['request']['intent'], rows[i+1]['binding']),
                 result_binding=rows[i+1]['binding'], trial_binding=rows[i]['event'].get('trial_binding'),
                 binding_error=rows[i]['event'].get('binding_error'),
                 synthetic_authorization=rows[i+1]['event'].get('synthetic_authorization'))
            for i in range(0, 2*(turn+1), 2)]


def validate_source(db, version, ref):
    """Bind a notebook tool source to its exact original dispatch and result journal."""
    return _prove_source(db, version, ref).event


def _prove_source(db, version, ref):
    if not isinstance(ref, str) or not re.fullmatch(r'(?:tool|prototype):[a-f0-9]{64}', ref):
        raise ValueError('invalid tool evidence reference')
    state = team_dispatch.status(db, version)
    workspace = team_dispatch.ws
    notebook = workspace.view(db, state['notebook'])
    registered = notebook['source_versions'].get(ref)
    from app.research_lab.team_submission_source import _row
    event = _row(db, workspace._subject(state['notebook']), registered)
    if event.get('op') != 'tool_source' or event.get('ref') != ref:
        raise ValueError('tool evidence has no exact registered source')
    consumed = consumed_history(db, version, event['task_id'], event['request_binding'], event['turn'])[-1]
    sent = team_dispatch.dispatch_record(db, version, event['task_id'], event['request_binding'])
    expected = dict(op='tool_source', ref=consumed['ref'], task_id=event['task_id'], role=sent['role'],
                    request_binding=event['request_binding'], turn=event['turn'],
                    result_binding=consumed['result_binding'], value=canonical(consumed['result']),
                    evidence_kind=evidence_kind(consumed['request']['intent'], consumed['result']))
    if (event != expected or notebook['sources'].get(ref) != event['value']
            or notebook['source_versions'].get(ref) != registered):
        raise ValueError('tool evidence differs from its bound result')
    result = consumed['result']
    lookup = None
    if result.get('operation') == MATERIAL_LOOKUP and result.get('status') == 'available':
        original, lookup = _prove_material_lookup(db, version, event['task_id'], event['request_binding'],
                                                 result['original_ref'], current=False)
        if original != result:
            raise ValueError('material evidence differs from its authorized original source')
    return _ToolSourceProof(deepcopy(event), notebook['source_versions'][ref], lookup)


def consumed_sources(db, version, task_id, binding, turn=None, *, start_turn=0):
    """Only completed results actually exposed by one exact role tool continuation."""
    if type(start_turn) is not int or start_turn < 0:
        raise ValueError('invalid tool source start turn')
    sent = team_dispatch.dispatch_record(db, version, task_id, binding)
    rows = specialist_rounds.history(db, ['role_local_tools', version, sent['role'], binding])
    if not rows:
        if turn is not None:
            raise ValueError('tool source turn has no journal')
        return {}
    if turn is None:
        if len(rows) % 2:
            raise ValueError('tool source is still unreconciled')
        turn = len(rows) // 2 - 1
    notebook = team_dispatch.ws.view(db, team_dispatch.status(db, version)['notebook'])
    result = {}
    for item in consumed_history(db, version, task_id, binding, turn)[start_turn:]:
        event = validate_source(db, version, item['ref'])
        result[item['ref']] = dict(value=event['value'], version=notebook['source_versions'][item['ref']])
    return result


def require_current_result(root, scope, result):
    if result.get('operation') in ('library_batch','library_batch_control'):
        from .research_library_batches import require_current_result as require_batch
        require_batch(root,scope,result)
    if result.get('operation') == 'library_key_diagnostics' and result.get('status') in ('available', 'partial'):
        from app.research_lab.library_key_diagnostics import verify
        if any(scope.get(key) != result['scope'][key]
               for key in ('project', 'chain', 'round_number', 'review_version') if key in scope):
            raise ValueError('library diagnostic research scope changed')
        verify(root, result, result['scope'])
    if result.get('operation') == 'library_qualify' and result.get('status') in ('available','partial'):
        from app.research_lab.library_qualification import verify
        # Provenance/task membership is already authenticated by validate_source.
        # Preflight scopes omit work_binding; dependencies can have another task.
        if any(scope.get(key)!=result['scope'][key] for key in ('project','chain','round_number','review_version') if key in scope):
            raise ValueError('library qualification research scope changed')
        verify(root,result,result['scope'])
    if result.get('operation') == 'library_register' and result.get('status') == 'available':
        from app.research_lab.library_qualification import verify_registration
        verify_registration(root,result,scope)
    if result.get('operation') == 'library_metadata' and result.get('status') == 'available':
        from app.research_lab.library_metadata import verify
        verify(result)
    if result.get('operation') == 'catalogue_profile' and result.get('status') in ('available','partial'):
        from app.research_lab.catalogue_profile import verify
        verify(root,result)
    if result.get('operation') == 'catalogue_inspect' and result.get('status') == 'available':
        if result != _catalogue_inspect(root, result['dataset_id']):
            raise ValueError('inspected source version or research permission changed')
    if result.get('operation') == 'catalogue_adopt' and result.get('status') == 'available':
        for selected in result['adopted']:
            require_current_result(root, scope, selected['inspection'])
    if result.get('operation') == CATALOGUE_DISCOVER and result.get('status') == 'available':
        seen = result.get('items', [])
        current = _catalogue_result(root, dataset_ids=[item['dataset_id'] for item in seen])
        present = {item['dataset_id']:item for item in current['items']}
        if (result != dict(current, items=seen, catalogue_version=seal(seen))
                or any(present.get(item['dataset_id']) != item for item in seen)):
            raise ValueError('catalogue metadata or local research permission changed')
    if result.get('operation') == MATERIAL_LOOKUP and result.get('status') == 'available':
        _, _, version, path = review.context(root, scope['project'])
        if version != scope['review_version'] or result.get('review_version') != version:
            raise ValueError('material lookup belongs to another review')
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            expected = _material_lookup_result(db, version, result['task_id'], result['request_binding'], result['original_ref'])
        if expected != result:
            raise ValueError('material lookup differs from its frozen authorized source')
        if result['original_ref'].startswith(('tool:', 'prototype:')):
            require_current_result(root, scope, json.loads(result['value']))
    if result.get('operation') == 'prototype_run':
        from app.research_lab import prototype, prototype_runner
        _, expected = prototype.require_original_identity(result['prototype'], result)
        execution = result['execution']
        if execution['kind'] == 'reused_output':
            _, _, version, path = review.context(root, scope['project'])
            if version != scope['review_version']:
                raise ValueError('prototype reuse is outside its current review')
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                source = validate_source(db, version, execution['source_ref'])
            prior = json.loads(source['value'])
            if (source['evidence_kind'] != 'synthetic_prototype' or prior.get('actual_output') is None
                    or prior['kernel_fingerprint'] != expected['kernel_fingerprint']):
                raise ValueError('prototype output reuse has no exact original kernel')
            require_current_result(root, scope, prior)
            compared = prototype.compare_output(result['prototype'], prior['actual_output'], original_identity=expected)
            reason = ('expectation_only' if prior['expectation_hash'] != expected['expectation_hash'] else 'no_executable_change')
            if (any(result.get(key) != value for key, value in compared.items()) or result['usage'] is not None
                    or execution['reuse_reason'] != reason):
                raise ValueError('prototype comparison differs from its original output')
            return
        if execution['kind'] != 'executed' or not re.fullmatch(r'[a-f0-9]{64}', execution['attempt_id']):
            raise ValueError('prototype has no exact local attempt')
        attempt = prototype_runner.read(root / 'prototype-attempts' / execution['attempt_id'], result['prototype'])
        if (attempt['status'] != 'succeeded' or attempt['result'] != {key: result[key] for key in attempt['result']}
                or result['usage'] != attempt['usage']):
            raise ValueError('prototype result differs from its actual local attempt')
    for receipt in result.get("available_price_receipts", ()):
        require_current_result(root, scope, receipt)
    if "result_ref" in result:
        intraday_reads.inspect(root, **{k: v for k, v in scope.items() if k != "work_binding"},
                               result_ref=result["result_ref"])
    if result.get("operation") == "lookup_industry_index":
        current = intraday_catalogue.preview("industry_directory", "all")
        if current["source_version"] != result["source_version"]:
            raise ValueError("identifier directory changed")
    if result.get("operation") == "listing_lookup":
        if intraday_catalogue.preview("listing_identity", "all")["source_version"] != result["source_version"]:
            raise ValueError("listing identity directory changed")
    if result.get("status") == "recipe_prechecked":
        from . import research_intraday_recipe as recipes
        recipe = recipes.PriceRecipe.model_validate(result["recipe"])
        candidate = recipes.preview(root, recipe=recipe, allowed_result_refs=recipes.result_refs(recipe),
                                    **{k: v for k, v in scope.items() if k != "work_binding"})
        if candidate["preview_hash"] != result["preview_hash"]:
            raise ValueError("recipe preview changed")


def _target(db, version, task_id, binding):
    rows = team_dispatch._history(db, version)
    task = team_dispatch._state(rows)["tasks"].get(task_id)
    if (not task or task["role"] not in ALLOWED or task["state"] != "dispatched" or task["binding"] != binding):
        raise ValueError("tool intent has no current dispatched role")
    return ["role_local_tools", version, task["role"], binding]


def _material_lookup_result(db, version, task_id, binding, ref, *, current=True):
    """Read one frozen safe owner material; no filesystem, dataset scan or new permission."""
    result, _ = _prove_material_lookup(db, version, task_id, binding, ref, current=current)
    return result


def _prove_material_lookup(db, version, task_id, binding, ref, *, current):
    from app.research_lab import team_owner_work, team_dispatch_summary
    with team_owner_work._read_snapshot(db), team_dispatch_summary.proof_scope(db) as scope:
        if scope['changes'] != db.total_changes:
            scope['memo'].clear()
            scope['changes'] = db.total_changes
        reusable = (not current and not scope['visiting'] and isinstance(ref, str)
                    and isinstance(db, specialist_rounds._ReadSnapshot) and db.in_transaction
                    and db.execute('PRAGMA query_only').fetchone()[0] == 1)
        key = ('material_lookup_origin', version, task_id, binding, ref)
        if reusable and key in scope['memo']:
            result = deepcopy(scope['memo'][key])
        else:
            changes = db.total_changes
            result = _material_lookup_proof_body(db, version, task_id, binding, ref, current=current)
            if db.total_changes != changes:
                scope['memo'].clear()
                scope['changes'] = db.total_changes
            elif (reusable and result[0].get('status') == 'available' and db.in_transaction
                  and db.execute('PRAGMA query_only').fetchone()[0] == 1):
                scope['memo'][key] = deepcopy(result)
    return result


def _material_lookup_proof_body(db, version, task_id, binding, ref, *, current):
    from app.research_lab import team_work_assignment
    rows = team_dispatch._history(db, version)
    sent = next((row['event'] for row in rows if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == task_id and row['event']['request']['binding'] == binding), None)
    if sent is None:
        raise ValueError('material lookup requires its exact dispatched task')
    dispatch_index = next(i for i, row in enumerate(rows) if row['event'] is sent)
    task = team_dispatch._state(rows[:dispatch_index + 1])['tasks'][task_id]
    if task.get('task_material_protocol') != team_work_assignment.TASK_MATERIAL_PROTOCOL:
        return dict(operation=MATERIAL_LOOKUP, status='rejected', code='material_directory_unavailable',
                    reason='This task has no frozen owner material directory.'), None
    actual = team_dispatch.require_input_scope(db, version, task_id, request_binding=binding)
    if actual is None or actual['row']['binding'] != task.get('scope_application'):
        raise ValueError('material directory has no exact paid owner publication scope')
    frozen = deepcopy(actual['scope'])
    dependency_dispatch = None
    if isinstance(ref, str) and ref not in frozen['materials'] and ref.startswith(('tool:', 'prototype:')):
        # Dispatch proved exact prerequisite work and froze its cited sources.
        # Reuse only that issued scope, never the whole notebook.
        values = sent['task']['materials']
        versions = sent['source_versions']
        if ref in values and ref in versions:
            source = validate_source(db, version, ref)
            if source['value'] != values[ref]:
                raise ValueError('dependency material differs from its original tool receipt')
            frozen['materials'][ref] = values[ref]
            frozen['source_versions'][ref] = versions[ref]
            dependency_dispatch = rows[dispatch_index]['binding']
    if not isinstance(ref, str) or ref not in frozen['materials']:
        return dict(operation=MATERIAL_LOOKUP, status='rejected', code='material_not_authorized',
                    reason='Select one material from the task authorization directory.'), None
    selected = team_work_assignment.selected_scope(db, version, task_id,
        task['scope_application'], request_binding=binding)['scope']
    if ref in selected['materials']:
        frozen['materials'][ref] = selected['materials'][ref]
        frozen['source_versions'][ref] = selected['source_versions'][ref]
    notebook = team_dispatch.ws.view(db, team_dispatch._state(rows)['notebook'])
    if current and (notebook['sources'].get(ref) != frozen['materials'][ref]
            or notebook['source_versions'].get(ref) != frozen['source_versions'][ref]):
        return dict(operation=MATERIAL_LOOKUP, status='rejected', code='material_version_changed',
                    reason='The authorized material changed; the task requires an explicit valid revision.'), None
    result = dict(operation=MATERIAL_LOOKUP, status='available', task_id=task_id, review_version=version,
                request_binding=binding, authorization_binding=actual['row']['binding'], original_ref=ref,
                original_source_version=frozen['source_versions'][ref], value=frozen['materials'][ref],
                content_hash=seal(frozen['materials'][ref]), formal_execution_authorized=False)
    if dependency_dispatch is not None:
        result['dependency_dispatch_binding'] = dependency_dispatch
    proof = _MaterialLookupProof(deepcopy(result), deepcopy(rows[dispatch_index]), deepcopy(actual['row']))
    return result, proof


def _require_current_material_lookup(db, version, proof):
    """Refresh one P0-proven selection, without replaying its paid owner scope."""
    result = proof.result
    if result['review_version'] != version:
        raise ValueError('material lookup belongs to another review')
    rows = team_dispatch._history(db, version)
    for original in (proof.dispatch_row, proof.authorization_row):
        matches = [row for row in rows if row['binding'] == original['binding']]
        if matches != [original]:
            raise ValueError('material lookup original authorization changed')
    notebook = team_dispatch.ws.view(db, team_dispatch._state(rows)['notebook'])
    ref = result['original_ref']
    if (notebook['sources'].get(ref) != result['value']
            or notebook['source_versions'].get(ref) != result['original_source_version']):
        raise ValueError('material lookup differs from its frozen authorized source')


def _require_current_source(db, root, version, scope, proof):
    """Refresh an actual local proof; public require_current_result stays strict."""
    event = proof.event
    state = team_dispatch.status(db, version)
    notebook = team_dispatch.ws.view(db, state['notebook'])
    records = specialist_rounds.history(db, team_dispatch.ws._subject(state['notebook']))
    matches = [row for row in records if row['binding'] == proof.notebook_version]
    if (len(matches) != 1 or matches[0]['event'] != event
            or notebook['sources'].get(event['ref']) != event['value']
            or notebook['source_versions'].get(event['ref']) != proof.notebook_version):
        raise ValueError('tool evidence current registered source changed')
    journal = specialist_rounds.history(db, ['role_local_tools', version, event['role'], event['request_binding']])
    results = [row for row in journal if row['binding'] == event['result_binding']]
    result = json.loads(event['value'])
    if len(results) != 1 or results[0]['event'].get('result') != result:
        raise ValueError('tool evidence original result changed')
    if proof.lookup is None:
        return result
    _, _, current, _ = review.context(root, scope['project'])
    if current != scope['review_version'] or result.get('review_version') != current:
        raise ValueError('material lookup belongs to another review')
    _require_current_material_lookup(db, version, proof.lookup)
    if proof.lookup.result != result:
        raise ValueError('material lookup proof differs from its actual result')
    if result['original_ref'].startswith(('tool:', 'prototype:')):
        require_current_result(root, scope, json.loads(result['value']))
    return None


def _append(db, subject, rows, event):
    doc = dict(parent=rows[-1]["binding"] if rows else None, decision=dict(subject=subject), event=event)
    binding = seal(doc)
    db.execute("INSERT INTO specialist_rounds VALUES (?,?,?,?)",
               (seal(subject), len(rows) + 1, binding, canonical(doc)))
    return binding


def _prototype_result(db, root, project, version, task_id, binding, turn, raw, *, read_only=False):
    from app.research_lab import prototype, prototype_runner
    try:
        spec = prototype.validate(raw)
    except ValidationError as error:
        result = prototype._failure(error)
        messages = {
            'table column names must be distinct',
            'each row must match its declared columns',
            'cell does not match its declared synthetic type',
            'exact comparison cannot use numeric tolerances',
            'comparison keys must be distinct declared columns',
            'key alignment needs explicit keys',
            'steps require unique names and previously defined inputs',
            'output must identify a declared table or step',
        }
        for safe, issue in zip(result['safe_errors'], error.errors(include_input=False, include_url=False)):
            kind = issue['type']
            safe['type'] = kind if re.fullmatch(r'[a-z0-9_]{1,64}', kind) else 'schema_validation'
            message = issue['msg'].removeprefix('Value error, ')
            if message in messages:
                safe['message'] = message
        return result
    except prototype.PrototypeError as error:
        return prototype._failure(error)
    sent = next(row['event'] for row in team_dispatch._history(db, version)
                if row['event']['op'] == 'dispatch' and row['event']['task_id'] == task_id
                and row['event']['request']['binding'] == binding)
    visible = dict(sent['task']['materials'])
    if turn:
        visible.update({ref: source['value'] for ref, source in consumed_sources(db, version, task_id, binding, turn - 1).items()})
    candidates = []
    for ref, value in visible.items():
        if ref.startswith('prototype:'):
            source = validate_source(db, version, ref)
            if source['value'] != value:
                raise ValueError('prototype visible parent source changed')
            prior = json.loads(value)
            if (prior.get('operation') == 'prototype_run'
                    and prior.get('status') in ('matched', 'mismatched')
                    and prior.get('actual_output') is not None
                    and prior.get('execution') and prior.get('prototype')):
                prototype.require_original_identity(prior['prototype'], prior)
                candidates.append((ref, prior, source['task_id']))
    if spec.parent_prototype is not None and spec.parent_prototype not in {ref for ref, _, _ in candidates}:
        return dict(status='rejected', reason='Prototype parent was not visible to this task step.',
            sample_scope='synthetic_only', formal_execution_authorized=False)
    expected = prototype.identity(spec)
    reused = next(((ref, prior) for ref, prior, _ in reversed(candidates)
                   if prior.get('kernel_fingerprint') == expected['kernel_fingerprint'] and prior.get('actual_output') is not None), None)
    if reused is not None:
        ref, prior = reused
        scope = dict(project=project, review_version=version)
        require_current_result(root, scope, prior)
        reason = ('expectation_only' if prior['expectation_hash'] != expected['expectation_hash'] else 'no_executable_change')
        return dict(prototype.compare_output(spec, prior['actual_output']), operation='prototype_run', prototype=spec.model_dump(),
            execution=dict(kind='reused_output', source_ref=ref, reuse_reason=reason), usage=None)
    if spec.parent_prototype is None and any(owner == task_id for _, _, owner in candidates):
        return dict(status='rejected', reason='A revised prototype must name its visible parent version.',
            sample_scope='synthetic_only', formal_execution_authorized=False)
    attempt_id = seal([project, version, task_id, binding, turn])
    try:
        operation = prototype_runner.read if read_only else prototype_runner.run
        attempt = operation(root / 'prototype-attempts' / attempt_id, spec)
    except (FileNotFoundError, prototype_runner.PrototypePending) as exc:
        raise review.RoleReceiptPending('original synthetic attempt requires reconciliation; do not repeat') from exc
    if attempt['status'] == 'succeeded':
        return dict(attempt['result'], operation='prototype_run', prototype=spec.model_dump(),
            execution=dict(kind='executed', attempt_id=attempt_id), usage=attempt['usage'])
    return dict(status='failed', sample_scope='synthetic_only', formal_execution_authorized=False,
        reason=attempt['error'], usage=attempt['usage'])


def _catalogue_result(root, *, dataset_ids=None):
    """Expose bounded typed metadata from registered local research sources only."""
    from app.research_lab import data_catalogue

    catalogue = (data_catalogue.list_catalogue(root) if dataset_ids is None else
        dict(initialized=(Path(root)/'metadata.sqlite').exists(),
             items=[dict(dataset_id=dataset_id,research_allowed=True) for dataset_id in dataset_ids]))
    items = []
    for summary in catalogue['items']:
        if summary.get('research_allowed') is not True:
            continue
        dataset_id = summary['dataset_id']
        from app.research_lab.library_qualification import verify_registered
        verify_registered(root,dataset_id)
        detail = data_catalogue.read_capability(root, dataset_id)
        source, facts = detail['source'], detail['facts']
        if source['research_allowed'] is not True:
            continue
        fields = facts['fields'] if facts else []
        symbols = source['symbols']
        if (not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', dataset_id)
                or any(not re.fullmatch(r'[\w\u3400-\u9fff]{1,128}', key) for key in fields)
                or any(not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', symbol) for symbol in symbols)
                or any(not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) for day in source['calendar'])):
            raise ValueError('unsafe catalogue metadata')
        items.append(dict(dataset_id=dataset_id, source_version=seal(source),
            facts_version=seal(facts) if facts else None, fields=fields, symbols=symbols,
            start=source['calendar'][0], end=source['calendar'][-1], calendar_count=len(source['calendar']),
            research_allowed=True, external_allowed=source['external_allowed'],
            facts_state=detail['facts_state'], diagnostics_state=detail['diagnostics_state'],
            observed_coverage_checked=False))
    return dict(operation=CATALOGUE_DISCOVER, status='available', initialized=catalogue['initialized'],
                items=items, catalogue_version=seal(items), rows_read=0, formal_execution_authorized=False)


def _catalogue_inspect(root, dataset_id):
    """Validate a registered local snapshot and read its footer without rows."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    from pathlib import Path
    from types import SimpleNamespace
    from app.research_lab import data_catalogue, dialogue
    from app.research_lab.planning import DatasetCapability, ResearchWorkspace

    from app.research_lab.library_qualification import verify_registered
    verify_registered(root,dataset_id)
    detail = data_catalogue.read_capability(root, dataset_id)
    if detail['source']['research_allowed'] is not True:
        raise ValueError('local research permission required')
    with dialogue.connection(root) as db:
        document = db.execute('SELECT document FROM flow_sources WHERE dataset_id=?', (dataset_id,)).fetchone()
    source = DatasetCapability.model_validate_json(document['document'])
    if {key: value for key, value in source.model_dump().items() if key != 'snapshot'} != detail['source']:
        raise ValueError('registered source changed during inspection')
    if (any(not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', symbol) for symbol in source.symbols)
            or any(not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) for day in source.calendar)):
        raise ValueError('unsafe source coverage metadata')
    # The existing path and digest guard only needs root. Avoid constructing
    # a writable workspace during a read-only catalogue operation.
    local = SimpleNamespace(root=Path(root).resolve())
    path = ResearchWorkspace._snapshot(local, source)
    columns = []
    with pq.ParquetFile(path) as parquet:
        for field in parquet.schema_arrow:
            if not re.fullmatch(r'[\w\u3400-\u9fff]{1,128}', field.name):
                raise ValueError('unsafe snapshot metadata')
            dtype = ('integer' if pa.types.is_integer(field.type) else 'floating' if pa.types.is_floating(field.type)
                     else 'string' if pa.types.is_string(field.type) else 'boolean' if pa.types.is_boolean(field.type)
                     else 'timestamp' if pa.types.is_timestamp(field.type) else 'other')
            columns.append(dict(name=field.name, storage_family=dtype))
        actual = dict(rows=parquet.metadata.num_rows, columns=columns, row_groups=parquet.metadata.num_row_groups)
    ResearchWorkspace._snapshot(local, source)
    current = data_catalogue.read_capability(root, dataset_id)
    if current['source'] != detail['source'] or current['facts'] != detail['facts']:
        raise ValueError('source permission or facts changed during inspection')
    return dict(operation='catalogue_inspect', status='available', dataset_id=dataset_id,
        source_version=seal(detail['source']), facts_version=seal(detail['facts']) if detail['facts'] else None,
        snapshot_sha256=source.sha256, research_allowed=True, external_allowed=source.external_allowed,
        declared_coverage=dict(symbols=source.symbols, start=source.calendar[0], end=source.calendar[-1],
                               calendar_count=len(source.calendar)),
        actual_snapshot=actual, verification_scope='snapshot_integrity_and_footer_only',
        observed_coverage_checked=False, rows_read=0, formal_execution_authorized=False)


def _catalogue_adopt(root, intent, history):
    from .research_internal_check import validate_role_operation
    error = validate_role_operation(intent, CATALOGUE_OPS)
    refs = intent.get('inspect_refs', [])
    if error or len(refs) != len(set(refs)) or re.search(r'(?i)(?:[a-z]:[\\/]|file:/|/home/|/mnt/)', intent['reason']):
        raise ValueError('invalid source adoption fields')
    inspections = {'tool:' + row['binding']: row['event']['result'] for row in history
                   if row['event'].get('op') == 'result' and row['event']['result'].get('operation') == 'catalogue_inspect'
                   and row['event']['result'].get('status') == 'available'}
    adopted = []
    for ref in refs:
        if ref not in inspections:
            raise ValueError('source adoption requires this task inspected version')
        inspection = inspections[ref]
        require_current_result(root, {}, inspection)
        adopted.append(dict(inspect_ref=ref, inspection=inspection))
    return dict(operation='catalogue_adopt', status='available', adopted=adopted, reason=intent['reason'],
                formal_execution_authorized=False)


def _qdc_read_operation(intent, rows):
    op = intent.get('op')
    if op in ('library_metadata', 'library_qualify', 'library_register', 'library_key_diagnostics', 'library_batch'):
        return True
    if op == 'catalogue_inspect':
        return bool(re.fullmatch(r'library_dataset_[a-f0-9]{64}', str(intent.get('dataset_id'))))
    if op == 'catalogue_adopt':
        refs = intent.get('inspect_refs')
        inspected = {'tool:' + row['binding'] for row in rows
            if (result := row['event'].get('result', {})).get('operation') == 'catalogue_inspect'
            and result.get('status') == 'available'
            and re.fullmatch(r'library_dataset_[a-f0-9]{64}', str(result.get('dataset_id')))}
        return isinstance(refs, list) and bool(refs) and all(isinstance(ref, str) and ref in inspected for ref in refs)
    return False


def _perform(root, scope, role, request, directory, price_refs, *, calendar=(), tool_history=(), action=None):
    intent = request.get("intent")
    purpose = request.get("purpose")
    if (request.keys() != {"intent", "purpose"} or not isinstance(purpose, str)
            or not purpose.strip() or len(purpose) > 600 or not isinstance(intent, dict)):
        raise ValueError("expected intent and a short purpose")
    op = intent.get("op")
    if not isinstance(op, str) or op not in ALLOWED[role]:
        raise ValueError("permitted operations: " + ", ".join(sorted(ALLOWED[role])))
    if op == 'library_metadata':
        from .research_internal_check import validate_role_operation
        from app.research_lab.library_metadata import discover
        if validate_role_operation(intent, CATALOGUE_OPS):
            raise ValueError('invalid library metadata operation')
        return discover(**{key: value for key, value in intent.items() if key != 'op'})
    if op == 'library_qualify':
        from app.research_lab.library_qualification import qualify
        return qualify(root,intent,scope,action=action)
    if op == 'library_key_diagnostics':
        from app.research_lab.library_key_diagnostics import diagnose
        return diagnose(root, intent, scope)
    if op == 'library_register':
        from .research_internal_check import LibraryRegister
        from app.research_lab.model_channel import configured_route
        from app.research_lab.library_qualification import register
        from app.research_lab.flow_v2 import ResearchFlowV2
        from app.research_lab.planning import ResearchWorkspace
        LibraryRegister.model_validate(intent)
        candidates=[row['event']['result'] for row in tool_history
            if row['event'].get('op')=='result' and 'tool:'+row['binding']==intent['qualification_ref']
            and row['event']['result'].get('operation')=='library_qualify']
        if len(candidates)!=1:
            raise ValueError('library registration requires this task qualification receipt')
        return register(ResearchFlowV2(ResearchWorkspace(root),configured_route()),candidates[0],scope)
    if op == CATALOGUE_DISCOVER:
        if set(intent) != {'op'}:
            raise ValueError('invalid catalogue discovery fields')
        return _catalogue_result(root)
    if op == 'catalogue_inspect':
        from .research_internal_check import validate_role_operation
        if validate_role_operation(intent, CATALOGUE_OPS):
            raise ValueError('invalid source inspection fields')
        return _catalogue_inspect(root, intent['dataset_id'])
    if op == 'catalogue_profile':
        from app.research_lab.catalogue_profile import run
        return run(root,intent)
    if op == 'catalogue_adopt':
        return _catalogue_adopt(root, intent, tool_history)
    if op == "discover" and intent.keys() in ({"op"}, {"op", "table", "partition"}):
        matches = directory if intent.keys() == {"op"} else [
            item for item in directory if (item["table"], item["partition"]) == (intent["table"], intent["partition"])]
        if not matches:
            return dict(status="not_selected")
        result = dict(status="available", directory=matches)
        if role == "method":
            from .research_intraday_recipe import review_capabilities

            result["preview_capabilities"] = review_capabilities(matches)
            filtered = []
            for ref, receipt in price_refs.items():
                checks = {k: v for k, v in scope.items() if k != "work_binding"}
                source_intent, current = intraday_reads.evidence_scope(root, **checks, result_ref=ref)
                if current != {k: v for k, v in receipt.items() if k != "cache_hit"}:
                    raise ValueError("read scope or source changed since publication")
                if any(p["table"] == source_intent["table"] and p["partition"] == current["partition"]
                       for p in matches):
                    filtered.append(dict(current, checked_scope=_wire_intent("data", {"intent": source_intent})))
            result["available_price_receipts"] = filtered
        return result
    if op == "lookup_industry_index" and intent.keys() == {"op", "query"}:
        from app.research_lab.intraday_identifiers import lookup_industry_index
        item = next((row for row in directory if row["table"] == "industry_directory"
                     and row["partition"] == "all" and not row["missing"]), None)
        if item is None:
            return dict(status="not_selected", reason="Identifier directory is not selected for this review.")
        result = lookup_industry_index(intent["query"], expected_source_version=item["source_version"])
        return dict(result, operation=op)
    if op == "listing_lookup" and intent.keys() == {"op", "day", "code"}:
        from datetime import date
        from app.research_lab.listing_identity import corroborate

        item = next((row for row in directory if row["table"] == "listing_identity"
                     and row["partition"] == "all" and not row["missing"]), None)
        if item is None:
            return dict(status="not_selected", reason="Listing identity directory is not selected.")
        if intent["day"] not in calendar:
            raise ValueError("candidate date is outside the registered calendar")
        result = corroborate(intent["code"], date.fromisoformat(intent["day"]),
                             expected_source_version=item["source_version"])
        return dict(result, operation=op)
    if op == "preview_recipe" and intent.keys() == {"op", "recipe"}:
        from . import research_intraday_recipe as recipes
        try:
            recipe = recipes.PriceRecipe.model_validate(intent["recipe"])
        except ValidationError as error:
            fields = {"operations", "op", "paired_returns", "peer_aggregate", "result_refs",
                      "anchor", "peers", "minimum_coverage", "metric", "denominator"}
            issues = [dict(loc=[p if isinstance(p, int) or p in fields else "unknown_field"
                                for p in issue["loc"]], type=issue["type"]) for issue in error.errors()[:8]]
            return dict(status="rejected", reason="Invalid price recipe contract.", issues=issues)
        candidate = recipes.preview(root, recipe=recipe, allowed_result_refs=price_refs, **{
            k: v for k, v in scope.items() if k != "work_binding"})
        return dict(status="recipe_prechecked", recipe=candidate["recipe"],
                    preview_hash=candidate["preview_hash"], execution_authorized=False)
    if op == "inspect" and intent.keys() == {"op", "result_ref"}:
        return intraday_reads.inspect(root, **{k: v for k, v in scope.items() if k != "work_binding"},
                                      result_ref=intent["result_ref"])
    if op == "trade_candidates" and intent.get("day") not in calendar:
        raise ValueError("candidate date is outside the registered calendar")
    table = {"members": "industry_history", "trade_window": "trades", "trade_candidates": "trades"}.get(
        op, intent.get("table"))
    allowed = {item["partition"]: item["source_version"] for item in directory if item["table"] == table}
    if not allowed:
        raise ValueError("selected partition unavailable for this operation")
    return intraday_reads.execute(root, **scope, intent=intent, allowed_sources=allowed)


def _latest_trial_selection(history):
    """Read choices whose own binding and authorization actually succeeded."""
    from app.research_lab.specialist_pilot import ResearchDesign
    for item in reversed(history):
        intent = item['request']['intent']
        binding = item.get('trial_binding')
        if (intent.get('op') != 'prototype_run' or item.get('binding_error') is not None
                or not item.get('synthetic_authorization') or not isinstance(binding, dict)
                or 'method_version' not in binding or 'method_design' not in intent):
            continue
        candidate = intent['method_design']
        if candidate is None:
            if binding['method_version'] is None:
                return None, item['ref']
            continue
        try:
            design = ResearchDesign.model_validate(candidate).model_dump()
        except ValidationError:
            continue
        if design == candidate and binding['method_version'] == seal(design):
            return design, item['ref']
    return None, None


def _bind_trial_request(db, version, task_id, binding, turn, intent, assigned, *, bound_method, design_refs):
    """Freeze only choices already made in this task, never infer a method from materials."""
    from app.research_lab import prototype
    from app.research_lab.specialist_pilot import ResearchDesign

    effective = deepcopy(intent)
    provenance = {}
    expected = {'op', 'prototype', 'method_design'} if bound_method else {'op', 'prototype'}
    if set(effective) - expected:
        return effective, provenance, 'Synthetic binding contains unsupported trial fields.'
    spec = effective.get('prototype')
    if not isinstance(spec, dict):
        return effective, provenance, 'Synthetic binding requires a prototype specification.'
    prior = consumed_history(db, version, task_id, binding, turn - 1) if turn else []
    visible = dict(assigned)
    evidence_refs = set(design_refs) & set(assigned)
    if turn:
        sources = consumed_sources(db, version, task_id, binding, turn - 1)
        visible.update({ref: item['value'] for ref, item in sources.items()})
        evidence_refs.update(sources)
    parents = {}
    referenced_parents = set()
    for ref, value in visible.items():
        if not ref.startswith('prototype:'):
            continue
        source = validate_source(db, version, ref)
        if source['value'] != value:
            raise ValueError('prototype visible parent source changed')
        result = json.loads(value)
        if (source['task_id'] == task_id and result.get('operation') == 'prototype_run'
                and result.get('status') in ('matched', 'mismatched')
                and result.get('actual_output') is not None and result.get('execution')
                and result.get('prototype')):
            prototype.require_original_identity(result['prototype'], result)
            parents[ref] = source
            referenced_parents.add(result['prototype']['parent_prototype'])
    parent = spec.get('parent_prototype')
    if parent is not None and parent not in parents:
        return effective, provenance, 'Synthetic binding parent is not a visible qualified product of this task.'
    if parent is None:
        leaves = set(parents) - referenced_parents
        if len(leaves) > 1:
            return effective, provenance, 'Synthetic binding has multiple parent products; choose parent_prototype.'
        parent = next(iter(leaves), None)
        spec['parent_prototype'] = parent
    provenance['parent_prototype'] = parent
    if not bound_method:
        return effective, provenance, None
    if 'method_design' not in effective:
        design, source = _latest_trial_selection(prior)
        effective['method_design'] = design
        if source is not None:
            provenance['method_source'] = source
    if effective['method_design'] is None:
        # An exploratory sample helps the role decide its method. It does not
        # certify a design and cannot acquire method-selection metadata below.
        provenance['method_version'] = None
        return effective, provenance, None
    try:
        design = ResearchDesign.model_validate(effective['method_design']).model_dump()
    except ValidationError:
        return effective, provenance, 'Synthetic binding method_design is incomplete.'
    if design != effective['method_design'] or set(design['evidence_refs']) - evidence_refs:
        return effective, provenance, 'Synthetic binding method_design cites unavailable task evidence.'
    provenance['method_version'] = seal(design)
    return effective, provenance, None


def _task_tool_inputs(rows, role):
    results = [row['event']['result'] for row in rows if row['event']['op'] == 'result']
    enabled = role == 'method' and any(result.get('operation') == 'prototype_capabilities'
                                       and result.get('task_tool_versions') is True for result in results)
    artifacts = {result['tool']['version']: result['tool'] for result in results
                 if result.get('operation') == 'prototype_define' and result.get('status') == 'defined'}
    return enabled, artifacts


def _require_synthetic_scope(ledger, project, chain, round_number, version):
    """Keep existing synthetic-task authority across an expired technical lease."""
    from app.research_lab import project_closure, team_model_authorization, model_channel
    project_closure.require_open(ledger, project)
    chain_budget.require_binding(ledger, project, chain, round_number)
    document = chain_budget._document(ledger, chain)
    if not document.get('team_authorization'):
        raise ValueError('Synthetic trials require the current team authorization.')
    reason = chain_budget._gate(ledger, document, project, round_number)
    if reason is None:
        return dict(kind='current_team_authorization', chain=chain, round_number=round_number,
                    review_version=version, technical_expires_at=document['expires_at'])
    if reason != 'expired' or round_number != 1:
        raise ValueError('Synthetic task authorization is not current.')
    consent = team_model_authorization.current_model_consent(ledger, chain, project, version,
        route=model_channel.configured_route())
    if (consent is None or consent['event']['consent']['mode'] != 'continuous_same_scope'
            or consent['event']['consent']['user_valid_until'] is not None):
        raise ValueError('Synthetic task authorization cannot extend a user deadline.')
    return dict(kind='continuous_same_scope', chain=chain, round_number=round_number,
                review_version=version, consent_binding=consent['binding'],
                technical_expires_at=document['expires_at'])


def accept(root, project, version, task_id, binding, chain, round_number, raw, *, turn):
    with ExitStack() as locks:
        return _accept(root, project, version, task_id, binding, chain, round_number, raw, turn=turn, locks=locks)


def _accept(root, project, version, task_id, binding, chain, round_number, raw, *, turn, locks):
    """Persist one tool request and its projected result; duplicate turns do not replay scans."""
    _, materials, current, path = review.context(root, project)
    if current != version or type(turn) is not int or turn < 0 or set(raw) != {"tool_request"}:
        raise ValueError("invalid or stale tool turn")
    intent = raw["tool_request"]
    if not isinstance(intent, dict) or len(canonical(intent).encode('utf-8')) > 140000:
        raise ValueError("malformed tool request")
    prototype_op = intent.get('op') in PROTOTYPE_OPS
    if not prototype_op and len(canonical(intent)) > 8192:
        raise ValueError('malformed tool request')
    request = dict(intent=intent, purpose="Bound specialist tool check")
    intent_hash = seal(intent)
    input_intent = deepcopy(intent)
    binding_error = None
    trial_binding = None
    scope = dict(project=project, chain=chain, round_number=round_number, review_version=version,
                 work_binding=binding)
    from app.research_lab import team_dispatch_summary
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True)) as db:
        with db, team_dispatch._write(db), team_dispatch_summary.proof_scope(db):
            subject = _target(db, version, task_id, binding)
            role = subject[2]
            task = team_dispatch.status(db, version)['tasks'][task_id]
            from .research_role_transport import _verify_successor_origin
            _verify_successor_origin(db, root, project, version, chain, task_id)
            if task['kind'] == 'assistance' and task['parent_origin']['kind'] == 'owner_stage':
                from .research_role_transport import verify_peer_origin
                verify_peer_origin(db, root, project, version, chain, task, current=True)
            rows = specialist_rounds.history(db, subject)
            index = turn * 2
            resuming = False
            if index < len(rows):
                if rows[index]["event"]["intent_hash"] != intent_hash:
                    raise ValueError("conflicting tool intent for this turn")
                request = deepcopy(rows[index]['event']['request'])
                intent = request['intent']
                frozen = rows[index]['event']
                if 'effective_intent_hash' in frozen and (
                        frozen['effective_intent_hash'] != seal(intent)
                        or frozen.get('input_intent') != input_intent):
                    raise ValueError('frozen synthetic request identity changed')
                binding_error = rows[index]['event'].get('binding_error')
                trial_binding = rows[index]['event'].get('trial_binding')
                action_id = rows[index]['binding']
                if index + 1 < len(rows):
                    existing = rows[index + 1]["event"]["result"]
                    validate_source(db, version, source_ref(intent, rows[index + 1]['binding']))
                    require_current_result(root, scope, existing)
                    return existing
                if intent.get('op') not in ('prototype_run', 'prototype_define', 'library_metadata',
                                          'library_qualify', 'library_register', 'library_batch', 'library_batch_control') or len(rows) != index + 1:
                    raise ValueError("tool turn is unreconciled")
                resuming = True
            if not resuming and len(rows) != index:
                raise ValueError("tool turn is out of order")
            from .research_team_round import _method_sdk_path
            checkpoint = _method_sdk_path(root, project, version, dict(task_id=task_id, binding=binding))
            start_turn = 0
            if checkpoint.exists():
                with closing(sqlite3.connect(checkpoint.as_uri() + '?mode=ro', uri=True)) as stage_db:
                    if stage_db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='method_stage'").fetchone():
                        start_turn = stage_db.execute('SELECT tool_start FROM method_stage').fetchone()[0]
            if intent.get('op') != 'prototype_run' and any(row["event"].get("intent_hash") == intent_hash
                                                         for row in rows[start_turn * 2:index]):
                raise RepeatedToolIntent("repeated tool intent without new evidence")
            sent = team_dispatch._sent(team_dispatch._history(db, version), task_id)
            outside_contract = intent.get('op') in CATALOGUE_OPS and intent['op'] not in {
                item.get('properties', {}).get('op', {}).get('const')
                for item in _schema_actions(_issued_schema(sent))}
            assigned = sent['task']['materials']
            from app.research_lab.specialist_pilot import method_trial_selection_allowed, method_design_refs
            bound_method = method_trial_selection_allowed(sent['task'])
            design_refs = method_design_refs(
                (sent['peer_packet'] if sent['request']['kind'] == 'assistance' else sent['method_packet'])['inputs'],
                assigned) if bound_method else set()
            tool_enabled, artifacts = _task_tool_inputs(rows[:index], role)
            selected_tool = input_intent.get('tool_version') if 'tool_version' in input_intent else None
            if not resuming and intent.get('op') == 'prototype_run' and 'tool_version' in intent:
                from app.research_lab import task_experiment

                if not tool_enabled:
                    binding_error = 'Discover prototype_capabilities before selecting a saved tool for this task.'
                else:
                    try:
                        prepared = task_experiment.prepare_intent(task_id, role, artifacts, intent)
                    except (ValidationError, ValueError) as error:
                        binding_error = task_experiment.invocation_feedback(error)
                    else:
                        intent = {key: value for key, value in intent.items() if key not in ('tool_version', 'sample')}
                        intent['prototype'] = prepared.model_dump()
                request = dict(intent=intent, purpose='Bound specialist tool check')
            if not resuming and intent.get('op') == 'prototype_run' and binding_error is None:
                intent, trial_binding, binding_error = _bind_trial_request(
                    db, version, task_id, binding, turn, intent, assigned,
                    bound_method=bound_method, design_refs=design_refs)
                request = dict(intent=intent, purpose='Bound specialist tool check')
            receipts = {}
            if role == "method":
                tasks = team_dispatch.status(db, version)["tasks"]
                for parent_id in tasks[task_id]["depends_on"]:
                    data = tasks[parent_id]
                    if data["role"] != "data" or data["state"] != "returned":
                        continue
                    history = specialist_rounds.history(db, ["role_local_tools", version, "data", data["binding"]])
                    for row in history:
                        item = row["event"].get("result", {})
                        if item.get("operation") == "minute_window" and item.get("status") == "available":
                            receipts[item["result_ref"]] = item
            if not resuming:
                event = dict(op='request', intent_hash=intent_hash, request=request)
                if intent.get('op') == 'prototype_run':
                    event.update(input_intent=input_intent, trial_binding=trial_binding,
                                 effective_intent_hash=seal(intent), binding_error=binding_error)
                action_id = _append(db, subject, rows, event)

        action = None
        if intent.get('op') in ('library_qualify', 'library_register', 'library_batch', 'library_batch_control'):
            from .research_team_worker import _consumer_lock
            if not locks.enter_context(_consumer_lock(root, 'team-tool-action-' + action_id + '.sqlite')):
                raise review.RoleReceiptPending('original library tool action is in progress')
            with db, team_dispatch._write(db):
                if review.context(root, project)[2] != version or _target(db, version, task_id, binding) != subject:
                    raise ValueError('library tool action scope changed')
                rows = specialist_rounds.history(db, subject)
                if rows[index]['binding'] != action_id:
                    raise ValueError('library tool action identity changed')
                if len(rows) > index + 1:
                    saved = rows[index + 1]
                    validate_source(db, version, source_ref(intent, saved['binding']))
                    require_current_result(root, scope, saved['event']['result'])
                    return saved['event']['result']
                action = dict(action_id=action_id, project=project, task_id=task_id, review_version=version,
                              request_binding=binding, chain=chain, turn=turn)

        synthetic_authorization = None
        try:
            with intraday_reads.chain_budget.connection(root) as ledger:
                if prototype_op:
                    try:
                        synthetic_authorization = _require_synthetic_scope(ledger, project, chain, round_number, version)
                    except ValueError as error:
                        raise _SyntheticAuthorizationUnavailable from error
                elif _qdc_read_operation(intent, rows):
                    from app.research_lab.library_qualification import check_local_read
                    check_local_read(root, ledger, scope)
                else:
                    intraday_reads._check(ledger, project, chain, round_number)
                sample_authorized = bool(intraday_reads.chain_budget._document(ledger, chain).get('team_authorization'))
            if outside_contract:
                result = dict(operation=intent['op'], status='rejected', code='operation_outside_issued_contract',
                    reason='This operation was not declared in this task\'s issued tool contract.')
            elif intent.get('op') == MATERIAL_LOOKUP:
                if set(intent) != {'op', 'ref'}:
                    result = dict(operation=MATERIAL_LOOKUP, status='rejected', code='invalid_material_lookup',
                                  reason='Provide one authorized material reference.')
                else:
                    with team_dispatch._write(db):
                        result = _material_lookup_result(db, version, task_id, binding, intent['ref'])
                        try:
                            require_current_result(root, scope, result)
                        except ValueError:
                            result = dict(operation=MATERIAL_LOOKUP,status='rejected',code='material_source_not_current',
                                reason='The original source version, permission or snapshot changed; request a current source review.')
            elif intent.get('op') in ('prototype_run', 'prototype_define') and not sample_authorized:
                result = dict(status='rejected', sample_scope='synthetic_only', formal_execution_authorized=False,
                    reason='Synthetic trials require the current team authorization; legacy budgets grant no trial permission.')
            elif binding_error is not None:
                result = dict(status='rejected', sample_scope='synthetic_only', formal_execution_authorized=False,
                    reason=binding_error)
            elif intent.get('op') == 'prototype_capabilities' and set(intent) == {'op'}:
                from app.research_lab import prototype
                result = dict(prototype.capabilities(), operation='prototype_capabilities')
            elif intent.get('op') == 'prototype_define' and tool_enabled and set(intent) == {'op', 'definition'}:
                from app.research_lab import task_experiment

                definition = task_experiment.Definition.model_validate(intent['definition'])
                artifact = task_experiment.define(task_id, role, definition,
                    parent=artifacts.get(definition.parent_version))
                result = dict(operation='prototype_define', status='defined', tool=artifact,
                              sample_scope='synthetic_only', formal_execution_authorized=False)
            elif intent.get('op') == 'prototype_run':
                from app.research_lab.specialist_pilot import ResearchDesign
                design = None
                expected_fields = {'op', 'prototype'}
                if bound_method and 'method_design' in intent:
                    expected_fields.add('method_design')
                if set(intent) != expected_fields:
                    raise ValueError('invalid method trial fields')
                if bound_method and intent.get('method_design') is not None:
                    design = ResearchDesign.model_validate(intent['method_design']).model_dump()
                    prior_scope = consumed_sources(db, version, task_id, binding, turn - 1) if turn else {}
                    visible = (design_refs & set(assigned)) | set(prior_scope)
                    if design != intent['method_design'] or set(design['evidence_refs']) - visible:
                        raise ValueError('invalid method trial design scope')
                result = _prototype_result(db, root, project, version, task_id, binding, turn, intent['prototype'])
                if bound_method and design is None:
                    result['validation_guidance'] = 'exploratory_trial_v1'
                elif bound_method and result.get('status') == 'matched':
                    result['validation_guidance'] = 'exact_tested_design_v1'
                    result['tested_method_design'] = deepcopy(design)
                    result['method_version'] = seal(design)
                    result['selection_contract'] = 'method_trial_selection_v1'
                if selected_tool is not None:
                    result['task_tool_version'] = selected_tool
            elif prototype_op:
                result = dict(status='rejected', sample_scope='synthetic_only', formal_execution_authorized=False,
                    reason='Invalid synthetic tool operation fields.')
            elif intent.get('op') == 'library_batch_control':
                from .research_library_batches import control_or_result
                result = control_or_result(root,db,scope=scope,subject=subject,action=action,spec=intent)
            elif intent.get('op') == 'library_batch':
                from .research_library_batches import start_or_result
                result = start_or_result(root,db,scope=scope,subject=subject,action=action,spec=intent)
            elif intent.get('op') in CATALOGUE_OPS:
                result = _perform(root, scope, role, request, (), {}, tool_history=rows, action=action)
            elif 'intraday_catalogue' not in assigned:
                result = dict(status='rejected', reason='This task has no selected intraday directory. '
                    'Use prototype_capabilities for synthetic operations, or report the evidence gap.')
            else:
                from .research_internal_check import validate_role_operation
                if assigned['intraday_catalogue'] != materials.get('intraday_catalogue'):
                    raise ValueError('read scope or source changed')
                directory = json.loads(assigned['intraday_catalogue'])['partitions']
                invalid = validate_role_operation(intent, ALLOWED[role] - PROTOTYPE_OPS)
                calendar = json.loads(assigned.get('dataset', '{}')).get('registered_calendar', ())
                result = invalid or _perform(root, scope, role, request, directory, receipts, calendar=calendar)
        except PermissionError:
            result = dict(operation=intent.get('op'),status='rejected',code='local_research_permission_unavailable',
                reason='The admitted local research purpose or source access is unavailable; do not retry unchanged.')
        except FileNotFoundError:
            result = dict(status="missing", reason="Selected partition is not locally available.")
            if intent.get('op') == 'library_key_diagnostics':
                result.update(operation=intent['op'], code='partition_unavailable',
                              formal_execution_authorized=False)
        except BatchRepairRequired as error:
            raise review.RoleReceiptPending('library batch repair_required: explicit reconciliation required') from error
        except review.RoleReceiptPending:
            raise
        except _SyntheticAuthorizationUnavailable:
            result = dict(status='rejected', sample_scope='synthetic_only', formal_execution_authorized=False,
                code='synthetic_authorization_not_current',
                reason='Synthetic task authorization is not current. Changing prototype parameters cannot repair permission.')
        except intraday_reads.ResearchChainExpired:
            result = dict(operation=intent.get('op'), status='rejected', code='research_chain_expired',
                reason='The research chain authorization expired. A current authorization is required to continue.',
                formal_execution_authorized=False)
            from app.research_lab.library_qualification import check_local_read
            if not _qdc_read_operation(intent, rows):
                try:
                    with intraday_reads.chain_budget.connection(root) as ledger:
                        check_local_read(root, ledger, scope)
                except (PermissionError, ValueError):
                    pass
                else:
                    result['guidance'] = ('This project has separate local QDC read authority. '
                        'library_metadata searches the source library. library_qualify checks a selected candidate.')
        except (KeyError, TypeError, ValueError) as error:
            # Keep diagnostics useful without projecting local paths or arbitrary input.
            reason = str(error)
            qualification_code = QUALIFICATION_DIAGNOSTICS.get(reason)
            if (intent.get('op') == 'catalogue_profile'
                    and reason == 'qualification requires an explicit ISO date or date-typed key'):
                qualification_code = 'explicit_date_key_required'
            trusted = ("permitted operations:", "local_read_", "read scope or source changed",
                       "expected one intraday window", "unsupported partition", "outside selected minute universe",
                       "unknown or unavailable result reference", "unsupported local read", "expected intent",
                       "selected partition unavailable", "identifier directory changed",
                       "provide one bounded index name or source code", "candidate date is outside",
                       "listing identity directory changed", "library ", "selected fields are outside library metadata fields",
                       "complete nonempty qualification required")
            if re.match(r"^operations\[[0-9]+\]: (?!.*(?:[\\/]|\b[A-Za-z]:)).{1,180}$", reason):
                trusted += ("operations[",)
            if intent.get('op') == 'library_batch' and isinstance(error, ValidationError):
                from app.research_lab.library_batch import Batch
                from app.research_lab.team_rejection import schema_fields
                fields = schema_fields(Batch.model_json_schema())
                errors = []
                for issue in error.errors(include_input=False, include_url=False, include_context=False)[:12]:
                    kind = issue['type']
                    location = (['adoption', 'max_nulls'] if kind == 'batch_null_limits' else
                                [part if type(part) is int or part in fields else 'unknown_field'
                                 for part in issue['loc'][:8]])
                    errors.append(dict(loc=location, type=kind if re.fullmatch(r'[a-z_]{1,64}', kind) else 'schema_validation'))
                result = dict(status='rejected', code='invalid_batch_parameters', errors=errors,
                    reason='Batch parameters violate the declared contract.',
                    guidance='adoption.max_nulls must declare a nonnegative limit for every source.fields entry, with no extra fields.')
            elif intent.get('op') == 'library_key_diagnostics' and reason in KEY_DIAGNOSTIC_ERRORS:
                result = dict(operation=intent['op'], status='rejected', code=KEY_DIAGNOSTIC_ERRORS[reason],
                    reason=reason, observed_coverage_checked=False, formal_execution_authorized=False)
            elif intent.get('op') in ('catalogue_profile', 'library_qualify') and qualification_code is not None:
                result = dict(operation=intent['op'], status='rejected', code=qualification_code,
                    reason=reason, observed_coverage_checked=False, formal_execution_authorized=False)
                if qualification_code == 'timestamp_transform_required':
                    result.update(parameter='timestamp_transform', guidance=(
                        'Provide an explicit unix_epoch transform with a supported unit, timezone and evidence basis. '
                        'The platform does not infer timestamp units or trading dates from integer values.'))
                elif result['code'] in ('explicit_date_key_required', 'trading_date_unestablished'):
                    result.update(parameter='date_field', guidance=(
                        'The selected date_field failed the stored column type check before coverage was measured. '
                        'Changing fields, symbols, start or end leaves that column type unchanged. '
                        'A supported key requires an ISO date string or a date-typed column with established semantics.'))
            else:
                public = reason in LIBRARY_QUALIFICATION_REASONS if intent.get('op') == 'library_qualify' else reason.startswith(trusted)
                result = dict(status="rejected", reason=reason if public else "Invalid tool scope or parameters.")
        except OSError:
            result = dict(status="unknown", reason="Local read cannot be reconciled; do not retry.")

        with db, team_dispatch._write(db):
            if review.context(root, project)[2] != version:
                raise ValueError("tool reply no longer matches the review")
            if _target(db, version, task_id, binding) != subject:
                raise ValueError("tool reply no longer matches the work")
            rows = specialist_rounds.history(db, subject)
            if intent.get('op') == 'library_metadata' and len(rows) > index + 1:
                saved = rows[index + 1]
                validate_source(db, version, source_ref(intent, saved['binding']))
                require_current_result(root, scope, saved['event']['result'])
                return saved['event']['result']
            event = dict(op="result", result=result)
            if synthetic_authorization is not None:
                event['synthetic_authorization'] = synthetic_authorization
            result_binding = _append(db, subject, rows, event)
            state = team_dispatch.status(db, version)
            team_dispatch.ws.add_tool_source(db, state['notebook'], task_id=task_id, role=role,
                request_binding=binding, turn=turn, result_binding=result_binding, result=result,
                ref=source_ref(intent, result_binding), evidence_kind=evidence_kind(intent, result))
    return result

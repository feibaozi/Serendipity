"""Lossless shared definitions and event-local retrieval cues for JEV binary tasks."""
from copy import deepcopy
import json
import math

from app.news_policy.traversal import digest, encoded


OPTIONS = {'include':'有直接讨论或可解释的合理联系，值得精读；尚不确定也保留，不代表影响已确认。',
           'exclude':'只有字面相似且无具体联系，或给定资料存在明确的不适用/范围冲突。'}


def unpack(state):
    result = {}
    for label, task in state['tasks'].items():
        packet = {key:state[key] for key in ('news','source_version','contract','prompt')}
        packet.update(event=state['events'][task['event_ref']], operation=task['operation'],
                      target_id=task['target_ref'], target_profile=state['profiles'][task['target_ref']])
        if task['operation'] == 'edge':
            packet['edge'] = state['edges'][task['edge_ref']]
            packet['source_profile'] = state['profiles'][packet['edge']['source']]
        result[label] = packet
    return result


def local_input(state, label):
    item = deepcopy(state['local_evidence'][label])
    for role in ('source','target'):
        ref = item.pop(role+'_view_ref', None)
        if ref is not None: item[role] = deepcopy(state['local_views'][ref])
    return item


def make_body(packets, evidence, *, share_identical_views=False):
    if not packets or set(packets) != set(evidence):
        raise ValueError('screening_evidence_identity_mismatch')
    first = next(iter(packets.values()))
    state = {key:first[key] for key in ('news','source_version','contract','prompt')}
    state.update(profiles={},events={},edges={},tasks={},local_views={},local_evidence={},
                 local_channel_contract='event_local_evidence_v1')

    def define(group, key, value):
        if key in state[group] and state[group][key] != value:
            raise ValueError('conflicting_shared_definition')
        state[group][key] = value

    questions = {}
    first_view_refs = {}
    for label, packet in packets.items():
        if any(packet[key] != state[key] for key in ('news','source_version','contract','prompt')):
            raise ValueError('mixed_news_or_contract')
        define('events', packet['event']['event_id'], packet['event'])
        define('profiles', packet['target_id'], packet['target_profile'])
        task = {'operation':packet['operation'], 'event_ref':packet['event']['event_id'],
                'target_ref':packet['target_id']}
        if packet['operation'] == 'edge':
            define('edges', packet['edge']['id'], packet['edge'])
            define('profiles', packet['edge']['source'], packet['source_profile'])
            task['edge_ref'] = packet['edge']['id']
        state['tasks'][label] = task
        item = deepcopy(evidence[label])
        for role in ('source','target'):
            if role not in item: continue
            view = item.pop(role)
            expected = packet['target_id'] if role == 'target' else packet['edge']['source']
            if view['object_id'] != expected:
                raise ValueError('local_object_identity_mismatch')
            ref = digest({'event':packet['event']['event_id'], 'view':view})
            if share_identical_views:
                serialized = json.dumps(view, ensure_ascii=False, separators=(',', ':'))
                ref = first_view_refs.setdefault(serialized, ref)
            define('local_views', ref, view)
            item[role+'_view_ref'] = ref
        if packet['operation'] == 'edge' and item['network']['edge'] != packet['edge']:
            raise ValueError('local_edge_changed')
        state['local_evidence'][label] = item
        questions[label] = {'type':'choice', 'criteria':OPTIONS, 'instructions':
            '遵守state.prompt，仅判断state.tasks.'+label+'。event_ref查events、target_ref查profiles；'
            'edge_ref如存在查edges及source画像。同时读取state.local_evidence.'+label+'及local_views引用。'
            '每题独立，只选include或exclude。名称/词法/向量只是检索线索，no_hit不是排除；'
            'vector_raw可能来自同篇其他事件，不能挪作当前事件事实。结合当前event、端点范围与边条件判断；'
            '画像、路径和上游候选不证明事件发生。'}
    if unpack(state) != packets:
        raise ValueError('lossy_screening_packet')
    body = {'model':'jev-1.14.0', 'state':json.dumps(state,ensure_ascii=False,separators=(',',':')),
            'questions':questions}
    if len(encoded(body).encode()) > 256000:
        raise ValueError('jev_wire_exceeds_capacity_no_truncation')
    return body


def validate_response(body, labels):
    if not isinstance(body,dict) or not isinstance(body.get('model'),str) or not body['model'].strip():
        raise ValueError('executed_model_missing')
    answers = body.get('answers')
    if not isinstance(answers,dict) or set(answers) != set(labels):
        raise ValueError('question_identity_changed')
    result = {}
    for key, answer in answers.items():
        if not isinstance(answer,dict) or answer.get('type') != 'choice' or answer.get('choice') not in OPTIONS:
            raise ValueError('invalid_binary_choice')
        confidence = answer.get('confidence')
        if isinstance(confidence,bool) or not isinstance(confidence,(int,float)) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError('invalid_confidence')
        result[key] = {'decision':answer['choice']}
    return result

"""Pure selection for new summary intake; historical summaries are unchanged.

The caller must first prove each answer's source with require_evidence. The
bounded facts in a summary packet do not themselves contain task/work scope.
This module checks that the resolved scopes cover those facts exactly; it does
not authenticate a source, infer equivalent questions, or choose an answer.
"""


class ConfirmedIntentRejected(ValueError):
    def __init__(self):
        super().__init__('ask_user requires an adopted question that has not already been answered')
        self.issues = [dict(path=['next_step'], rule='unanswered_adopted_question_required')]


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _answered_identities(packet, answered):
    """Match caller-proven scopes to the exact confirmed facts in this packet."""
    facts = packet.get('user_clarifications', [])
    if not isinstance(facts, list) or not isinstance(answered, list):
        raise ValueError('confirmed intent facts and resolved scopes must be lists')
    by_binding = {}
    for fact in facts:
        if (not isinstance(fact, dict) or not _nonempty(fact.get('binding'))
                or not _nonempty(fact.get('question')) or not _nonempty(fact.get('answer'))):
            raise ValueError('exact confirmed intent fact required')
        if fact['binding'] in by_binding:
            raise ValueError('duplicate confirmed intent fact binding')
        by_binding[fact['binding']] = fact
    seen, identities = set(), set()
    for scope in answered:
        if isinstance(scope,dict) and 'request_id' in scope:
            expected={'binding','owner_work_id','owner_step_binding','request_id','question','request_kind','request_scope'}
            if (set(scope)!=expected or any(not _nonempty(scope[k]) for k in expected-{'request_scope'})
                    or scope['binding'] in seen or scope['binding'] not in by_binding):
                raise ValueError('resolved owner request requires its exact confirmed origin')
            fact=by_binding[scope['binding']]
            if (fact['question']!=scope['question'] or fact.get('request_kind')!=scope['request_kind']
                    or fact.get('request_scope')!=scope['request_scope']):
                raise ValueError('resolved owner request differs from its confirmed packet fact')
            seen.add(scope['binding'])
            identities.add(('owner_request',scope['request_kind'],scope['question'],scope['request_scope']))
            continue
        if (not isinstance(scope, dict) or set(scope) != {'binding', 'task_id', 'work_id', 'question'}
                or not all(_nonempty(value) for value in scope.values())):
            raise ValueError('resolved confirmed intent requires binding, task, work and question')
        binding = scope['binding']
        if (binding in seen or binding not in by_binding
                or scope['question'] != by_binding[binding]['question']):
            raise ValueError('resolved intent scope differs from its confirmed packet fact')
        seen.add(binding)
        identities.add((scope['task_id'], scope['work_id'], scope['question']))
    if seen != set(by_binding):
        raise ValueError('every confirmed packet fact requires its proven original scope')
    return identities


def unanswered_questions(packet, summary, *, answered):
    """Return adopted, returned clarification questions not answered at this origin.

``answered`` is a list of {binding, task_id, work_id, question}, resolved by the
caller from the actual source behind each packet.user_clarifications record.
Task/work/question comparisons are exact; a different legitimate question or
work remains eligible. Method proposals are not authenticated intent intake.
"""
    identities = _answered_identities(packet, answered)
    choices = {choice['task_id']: choice for choice in summary['items']}
    if len(choices) != len(summary['items']):
        raise ValueError('one summary choice per task required')
    result, seen = [], set()
    for item in packet['items']:
        if item['task_id'] in seen:
            raise ValueError('duplicate task in clarification evidence')
        seen.add(item['task_id'])
        if item['role'] != 'clarification' or item['state'] != 'returned':
            continue
        choice = choices.get(item['task_id'])
        if choice is None or choice['outcome'] != 'adopt':
            continue
        if (choice['work_id'] != item['work_id'] or not _nonempty(item['work_id'])
                or choice['role'] != 'clarification'):
            raise ValueError('clarification choice requires the exact returned role work')
        ambiguity = (item.get('reply') or {}).get('ambiguity')
        question = ambiguity.get('question') if isinstance(ambiguity, dict) else None
        if not _nonempty(question):
            continue
        identity = (item['task_id'], item['work_id'], question)
        if identity not in identities:
            result.append(dict(task_id=item['task_id'], work_id=item['work_id'], question=question))
    return result


def require_new_question(packet, summary, *, answered):
    """Guard only new ask_user intake; never revalidate a frozen saved summary."""
    request=summary.get('user_request')
    if request is not None:
        from .team_dispatch_summary import UserRequest
        request=UserRequest.model_validate(request)
        if summary['next_step']!='ask_user' or set(request.refs)-set(packet['materials']):
            raise ValueError('owner user request requires ask_user and current permitted evidence refs')
        identities=_answered_identities(packet,answered)
        if ('owner_request',request.kind,request.question,request.scope) in identities:
            raise ConfirmedIntentRejected()
        return
    if summary['next_step'] == 'ask_user' and not unanswered_questions(packet, summary, answered=answered):
        raise ConfirmedIntentRejected()

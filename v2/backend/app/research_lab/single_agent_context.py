"""Read current work directly before serializing SDK messages."""
import json
import hashlib
from langchain_core.messages import HumanMessage, SystemMessage
from .single_agent_state import current_state
from .execution import write_json
from .single_agent_facts import plan_facts
from . import single_agent_shared as shared


def catalogue_success(result):
    return isinstance(result, dict) and (
        'items' in result or ('candidate_id' in result and 'fields' in result))


class CurrentWork:
    def __init__(self, directory):
        self.directory = directory
        self.path = directory / 'work.json'
        self.event = None
        self.tool_turn_start = None
        self.project = None
        self.value = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {
            'task': '', 'request': '', 'facts': {}}

    def receive(self, text):
        if text:
            if self.path.exists():
                self.value = json.loads(self.path.read_text(encoding='utf-8'))
            if not self.value['task']:
                self.value['task'] = text
            self.value['request'] = text
            self.save()

    def save(self):
        write_json(self.path, self.value)

    def record_catalogue(self, call, result):
        reference = result.get('reference') or call['args'].get('reference')
        path = self.directory / 'tools' / (str(reference) + '.json')
        artifact = {}
        if path.is_file():
            artifact = json.loads(path.read_text(encoding='utf-8'))
            stamp = artifact.get('metadata_stamp')
            if stamp != self.value.get('catalogue_stamp'):
                self.value['facts'].pop('catalogue', None)
                self.value['catalogue_stamp'] = stamp
        catalogue = self.value['facts'].setdefault('catalogue', dict(tables={}, queries={}))
        if 'catalogue_version' in result:
            catalogue['catalogue_version'] = result['catalogue_version']
        for item in result.get('items', []):
            table = catalogue['tables'].setdefault(item['candidate_id'], {})
            table.update(item)
        if 'candidate_id' in result:
            table = catalogue['tables'].setdefault(result['candidate_id'], {})
            table.update({key: value for key, value in result.items() if key not in {
                'fields', 'page', 'reference', 'metadata_reused', 'reused', 'next_action'}})
            fields = table.setdefault('fields', {})
            fields.update({field['name']: field for field in result['fields']})
        arguments = dict(candidate_id=call['args'].get('candidate_id', ''),
                         query=call['args'].get('query', ''),
                         offset=call['args'].get('offset', 0))
        if call.get('name') == 'recall':
            page = result.get('page') or {}
            request = artifact.get('request') or {}
            arguments = dict(candidate_id=result.get('candidate_id', ''),
                query=page.get('query', request.get('query') or ''),
                offset=page.get('offset', request.get('offset', 0)))
        key = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
        catalogue['queries'].setdefault(key, {}).update(dict(
            arguments=arguments, page=result.get('page'), reference=reference,
            matches=([item['candidate_id'] for item in result['items']] if 'items' in result
                     else [field['name'] for field in result['fields']])))
        if 'facets' in result:
            catalogue['queries'][key]['facets'] = result['facets']
        self.value['facts'].pop('search', None)
        self.value['facts'].pop('candidate', None)

    def readable_file(self, name, content):
        folder = self.directory / 'context'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        if not path.exists() or path.read_text(encoding='utf-8') != content:
            path.write_text(content, encoding='utf-8')
        return '/context/' + name

    def catalogue_view(self):
        catalogue = self.value['facts']['catalogue']
        content = json.dumps(catalogue, ensure_ascii=False)
        return dict(path=self.readable_file('catalogue.json', content),
                    known_table_count=len(catalogue['tables']))

    def results(self):
        """Expose fixed current artifacts, without selecting them by the user's question."""
        library = shared.library()
        results = dict(resources=dict(shared_library='/library',
            data_notes=sorted(p.name for p in (library / 'data-notes').iterdir() if p.is_file()),
            methods=sorted(p.name for p in (library / 'methods').iterdir() if p.is_dir())))
        state = current_state(self.directory)
        method_path = self.directory / 'method.json'
        if method_path.is_file():
            method = json.loads(method_path.read_text(encoding='utf-8'))
            if method is not None:
                trial_path = self.directory / 'trial.json'
                trial = json.loads(trial_path.read_text(encoding='utf-8')) if trial_path.is_file() else None
                response = trial['response'] if trial and trial['method_version'] == method['version'] else {}
                results['current_method'] = dict(files=list(method['files']),
                    entrypoint='/workspace/method/method.py:run(inputs, output_dir)',
                    trial={key: response[key] for key in ('status','sample_scope','assertions_run') if key in response})
        plan_path = self.directory / 'plan.json'
        if plan_path.exists():
            plan = json.loads(plan_path.read_text(encoding='utf-8'))
            if state['phase'] == 'plan_outdated':
                results['plan'] = dict(status='outdated')
            else:
                results['plan'] = plan_facts(plan)
                results['trial'] = {key: plan.get('synthetic_trial', {}).get(key)
                                    for key in ('status', 'difference_count', 'sample_scope')}
                results['recorded_evidence'] = dict(
                    source_version_recorded=bool(plan.get('source_version')))
        results['state'] = state
        if state['phase'] in {'awaiting_review', 'awaiting_delivery', 'delivered'}:
            execution = json.loads((self.directory / (
                'execution-' + state['plan_id'] + '.json')).read_text(encoding='utf-8'))
            results['recorded_evidence']['execution_input_fingerprints_recorded'] = bool(
                execution.get('inputs'))
            results['execution_results'] = dict(
                location='/results/' + state['plan_id'],
                files=[item['path'] for item in execution['artifacts']],
                access='read_only',
                verification_scope='仅核对已存输入输出的完整性和程序结构；未独立复算算法，也未验证研究结论或正文')
        if state['reviewed']:
            results['review'] = state['review']
        answer_path = self.directory / 'current.json'
        if answer_path.exists() and state['phase'] not in {'awaiting_review', 'awaiting_delivery', 'running'}:
            results['current_answer'] = json.loads(
                answer_path.read_text(encoding='utf-8')).get('answer')
        return results

    def select(self, messages):
        if self.project is not None:
            self.project.sync()
        self.value = json.loads(self.path.read_text(encoding='utf-8'))
        replies = []
        index = len(messages) - 1
        while index >= 0 and messages[index].type == 'tool':
            replies.append(messages[index])
            index -= 1
        replies.reverse()
        current_catalogue = []
        current_catalogue_ids = set()
        if replies:
            assistant = messages[index]
            calls = {call['id']: call for call in assistant.tool_calls}
            if set(calls) != {reply.tool_call_id for reply in replies}:
                raise ValueError('Current tool cycle is incomplete')
            for reply in replies:
                call = calls[reply.tool_call_id]
                try:
                    result = json.loads(reply.content)
                except (ValueError, TypeError):
                    result = {'diagnostic': reply.content}
                if not isinstance(result, dict):
                    continue
                name = call['name']
                if name not in {'catalogue', 'recall', 'check_coverage',
                                'prepare_dataset', 'trial_method',
                                'submit_plan', 'review_execution'}:
                    continue
                failed = result.get('status') in {
                    'invalid_request', 'not_ready', 'source_unavailable', 'platform_error',
                    'execution_failed', 'execution_pending', 'failed'}
                slot = 'diagnostic' if failed else name
                if not failed:
                    self.value['facts'].pop('diagnostic', None)
                if name in {'catalogue', 'recall'} and catalogue_success(result):
                    self.record_catalogue(call, result)
                    current_catalogue.append(result)
                    current_catalogue_ids.add(reply.tool_call_id)
                    continue
                if name == 'catalogue' and not failed:
                    slot = 'candidate' if 'candidate_id' in result else 'search'
                if 'items' in result:
                    result = {'reference': result.get('reference'), 'page': result.get('page'),
                              'items': [{k: item[k] for k in
                                         ('candidate_id', 'logical_key', 'table_label') if k in item}
                                        for item in result['items']]}
                if name in {'submit_plan', 'review_execution'} and not failed:
                    self.value['facts'] = {key: value for key, value in self.value['facts'].items()
                                           if key == 'catalogue'}
                self.value['facts'][slot] = {'tool': name, 'result': result}
            self.save()
        note_path = self.directory / 'note.json'
        note = json.loads(note_path.read_text(encoding='utf-8')) if note_path.exists() else {}
        context = [messages[0]] if messages and messages[0].type == 'system' else []
        artifacts = self.results()
        facts = {key: value for key, value in self.value['facts'].items()
                 if not artifacts.get('review') or key == 'catalogue'}
        if 'catalogue' in facts:
            facts = dict(facts, catalogue=self.catalogue_view())
        actions = {
            'awaiting_review': '复核当前执行；完成后解释证据能支持什么以及研究限制。平台已提供确定事实。',
            'awaiting_delivery': '平台已展示确定事实且复核通过，当前只需补充研究解释与必要建议。',
        }
        context.append(HumanMessage(content=json.dumps({
            'current_task': self.value['task'],
            'current_action': actions.get(artifacts['state']['phase'], '回答最新用户要求'),
            'current_results': facts,
            'current_artifacts': artifacts},
            ensure_ascii=False)))
        if note.get('note'):
            context.append(HumanMessage(content=json.dumps(dict(research_opinion=note['note'],
                independently_verified=False), ensure_ascii=False)))
        context.append(HumanMessage(content=self.value['request']))
        if self.event and not replies:
            context.append(SystemMessage(content='平台事件：' + self.event))
        self.event = None
        if self.tool_turn_start is None:
            self.tool_turn_start = index if replies else len(messages)
            if replies:
                while self.tool_turn_start > 0 and messages[self.tool_turn_start - 1].type in {'ai', 'tool'}:
                    self.tool_turn_start -= 1
        tail = []
        current_ids = {reply.tool_call_id for reply in replies}
        for message in messages[self.tool_turn_start:]:
            if (message.type == 'tool' and message.tool_call_id not in current_ids
                    and isinstance(message.content, str) and len(message.content) > 2000):
                body = message.content
                name = 'tool-' + hashlib.sha256(body.encode()).hexdigest()[:24] + '.txt'
                message = message.model_copy(update={'content': json.dumps(dict(status='saved',
                    path=self.readable_file(name, body), characters=len(body)))})
            tail.append(message)
        return [*context, *tail]

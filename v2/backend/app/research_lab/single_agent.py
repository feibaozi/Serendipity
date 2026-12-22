"""One research conversation using the deployed Deep Agents harness."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import uuid
import pyarrow as pa
from pydantic import ValidationError

from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver

from . import library_metadata, method_harness, model_channel
from .execution import write_json
from .native_method_channel import normalize_response
from .planning import seal
from .runtime import require_runtime
from . import single_agent_tools, single_agent_dataset
from .single_agent_project import Project, environment
from .method_sandbox import connect_local_engine
from . import single_agent_execution
from .single_agent_context import CurrentWork
from .single_agent_cache import ToolResults
from . import single_agent_shared as shared
from .single_agent_lifecycle import diagnostic
from .single_agent_state import current_state

ROOT = Path(__file__).resolve().parents[4] / 'data/single_agent'
READER_VERSION = hashlib.sha256(b''.join(Path(module.__file__).read_bytes() for module in
    (library_metadata, single_agent_tools, single_agent_dataset, single_agent_dataset.catalogue_profile))).hexdigest()
PROMPT = """你是研究 Agent。自行查找数据，核查口径并设计方法。
元数据是声明信息。只读覆盖核查已有权限，可直接调用，无需用户再批准。
覆盖核查不计算真实题目答案。可自行设计合成样例并试跑统计方法。
缺行或零成交不能单独证明停牌，目录缺覆盖不能证明实际无数据。
正式计算须提交具体计划并获得用户明确批准启动。
有工具可解决的问题应实际调用。工具范围不足时明确列出尚需的能力与证据。
平台自动展示已选字段、类型、单位、范围、统计规则和验证事实。正文专注选择理由、证据解释与研究建议，无需重抄事实清单或记录完成状态。
证据或判断变化时可在研究工具的 note 参数更新笔记，无需额外一轮。
用户修改研究要求后，用 remember 的 task 保存合并后的完整有效任务。
笔记保存影响后续工作的新增判断，必要时用 recall 定向查阅。
只陈述实际可读证据。工具未提供的真实数值、日期及统计判断不能补写。
区分实际观测、处理规则和原因；成因缺证据时保留未知。例如传感器两天无记录，仅凭日期不能确认设备停机。
区分方法能力与本次验证范围。例如程序支持保留并列值，样例未含并列时，只能说明设计规则。
只为影响当前答案的具体缺口使用工具。成功核查直接复用，证据足够就交付，笔记无需转抄工具状态。
用户正文省略内部编号。
编辑只输出所指文字的改写，保留事实和不确定性，遵守用户明确的格式及长度要求。
"""


def catalogue_detail(item, query='', offset=0):
    if type(offset) is not int or offset < 0:
        raise ValueError('field offset must be a nonnegative integer')
    terms = [term.casefold() for term in library_metadata._search_terms(query)]
    fields = item['fields']
    matches = [
        field for field in fields
        if not terms or all(term in ' '.join([
            field['name'], field.get('description') or '', *field.get('aliases', [])
        ]).casefold() for term in terms)]
    result = {key: item[key] for key in (
        'candidate_id', 'logical_key', 'table_label', 'description',
        'coverage', 'frequency', 'registered') if key in item}
    result['fields'] = matches[offset:offset + 10]
    result['page'] = dict(scope='fields', query=query, total=len(matches), match_mode='all_terms',
        field_count=len(fields), offset=offset, limit=10,
        has_more=offset + len(result['fields']) < len(matches))
    return result


def research_tools(directory, project):
    cache = ToolResults(shared.cache() / 'tools')

    def save_note(note):
        if note is not None:
            write_json(directory / 'note.json', dict(note=note))

    def authority(candidate_id):
        root = library_metadata._source_root()
        index = shared.cache() / 'indexes' / version() / 'qdc_catalogue.sqlite'
        with sqlite3.connect(index.resolve().as_uri() + '?mode=ro', uri=True) as db:
            row = db.execute('SELECT item_json FROM catalogue_items WHERE candidate_id=?',
                             (candidate_id,)).fetchone()
        if row is None:
            raise ValueError('Inspect the current candidate before coverage checking')
        item = json.loads(row[0])
        signature = []
        for part in item['partitions']:
            path = root / item['dataset_folder'] / part['partition']
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise ValueError('Source path outside authorized library')
            with path.open('rb'):
                pass
            stat = path.stat()
            if stat.st_size != part['bytes']:
                raise ValueError('Source size changed; refresh its manifest before reuse')
            signature.append((part['partition'], stat.st_size, stat.st_mtime_ns))
        return seal(signature)

    def version():
        root = library_metadata._source_root()
        paths = [root / '.qdc/marker.json', root / '数据字典.json', *root.glob('*/.sku.json')]
        return seal(dict(source=str(root.resolve()), format=library_metadata.INDEX_FORMAT_VERSION, reader=READER_VERSION,
            files=[(str(p.relative_to(root)), hashlib.sha256(p.read_bytes()).hexdigest())
                   for p in sorted(paths)]))
    def method_action(callback):
        try:
            return callback()
        except ValidationError as error:
            return dict(status='invalid_request', issues=[dict(path=x['loc'], code=x['type'])
                        for x in error.errors(include_input=False, include_url=False)])
        except (ValueError, FileNotFoundError) as error:
            return dict(status='invalid_request', reason=str(error))
        except pa.ArrowException as error:
            return dict(status='platform_error', reason='Columnar reader failed', error_type=type(error).__name__)

    @tool
    def published_daily_catalogue(publication_id: int | None = None) -> dict:
        """List current daily products, available scopes and units without metric values.

        Use product_id, symbol, start, end, columns in prepare_dataset inputs.
        An explicit publication_id selects a fixed publication instead.
        Select standard value columns. Instrument/date keys are included automatically.
        """
        return method_action(lambda: single_agent_dataset.published_daily_catalogue(publication_id))

    @tool
    def prepare_dataset(inputs: dict, note: str | None = None) -> dict:
        """Prepare named input selections and program schemas without reading metric values.

        inputs maps program input alias to {candidate_id, symbol_field, date_field,
        start, end, columns, symbols?}. Omitted/null symbols means all objects in
        this source/date range; a list selects exact keys, [] selects none.
        columns maps program column name to source field.
        Dates are ISO YYYY-MM-DD. Optional timestamp_transform contains unit and timezone,
        only for integer epoch time (no basis/kind field). Preserve full time and object keys.
        Returns dataset_handle and inferred program schemas. Real copies remain
        outside the development workspace and are materialized only after approval.
        Published daily inputs instead use {product_id, symbol, start, end,
        columns: [standard value column names]}; inspect published_daily_catalogue.
        Use publication_id instead of product_id for an explicit fixed publication.
        Platform includes instrument_id and trade_day string keys automatically.
        """
        save_note(note)
        return method_action(lambda: single_agent_dataset.prepare(directory, inputs))

    @tool
    def method_capabilities() -> dict:
        """Read Python entrypoint, installed libraries, current files and physical budgets."""
        return dict(entrypoint='/workspace/method/method.py:run(inputs, output_dir)',
            contract='inputs maps aliases to Parquet directories in formal execution, and your synthetic paths in trials. Write result files to output_dir.',
            workspace='/workspace', shared_library='/library', development='Use native file and execute tools for methods and synthetic samples. /context and /results are read-only; real inputs are absent from this workspace and enter only the approved execution container.',
            environment=project.environment, resource_budgets=vars(project.backend.limits))

    @tool
    def trial_method(inputs: dict[str, str], assertions: str | None = None,
                     note: str | None = None) -> dict:
        """Run current Python project on synthetic workspace inputs in a fresh container.

        inputs maps aliases to invented files/directories. Optional assertions names
        your Python checks file, with inputs and output_dir globals. Original errors
        and synthetic outputs remain readable. Identical successful trial is reused.
        """
        save_note(note)
        return method_action(lambda: project.trial(inputs, assertions))
    @tool
    def remember(note: str, task: str | None = None) -> dict:
        """Update the current research note with decisions, selected evidence, gaps and next action.

        Keep it concise; combine this with other useful tools in one turn.
        Earlier tool details remain locally retrievable through recall.
        """
        save_note(note)
        if task is not None:
            work = CurrentWork(directory)
            work.value['task'] = task
            work.save()
        return dict(saved=True)

    @tool
    def recall(reference: str) -> dict:
        """Retrieve old tool details by their 32-character tool reference.

        Current plan and execution status are already in current_artifacts.
        Plan IDs are not tool references.
        """
        if len(reference) != 32 or any(c not in '0123456789abcdef' for c in reference):
            return dict(status='invalid_reference')
        path = directory / 'tools' / (reference + '.json')
        if not path.is_file():
            return dict(status='not_found')
        value = json.loads(path.read_text(encoding='utf-8'))
        try:
            if value.get('metadata_stamp') != version():
                return dict(status='stale', reason='Source metadata changed; inspect current metadata')
        except (OSError, ValueError):
            return dict(status='source_unavailable', reason='Current source access could not be verified')
        if 'item' in value:
            return {key: value['item'][key] for key in (
                'candidate_id', 'logical_key', 'table_label', 'description',
                'coverage', 'frequency', 'registered', 'fields', 'page') if key in value['item']}
        return {k: value[k] for k in ('items','page','facets','catalogue_version','published_products') if k in value}
    @tool
    def catalogue(query: str = '', candidate_id: str = '', offset: int = 0,
                  note: str | None = None) -> dict:
        """Search QDC metadata; use returned candidate_id to inspect field definitions.

        Without candidate_id, search tables; empty query lists available sources.
        With candidate_id, query searches field names, descriptions and aliases.
        Space-separated terms must ALL match, case-insensitively, in both modes.
        Empty query lists fields. Both modes use offset, ten items per page.
        page.total counts matches; page.field_count counts all declared fields.
        A partial field page does not prove other fields are absent. Use query
        or offset to inspect more; recall returns the same saved page.
        Metadata is declared coverage only, not observed data or computed results.
        """
        save_note(note)
        try:
            if type(offset) is not int or offset < 0:
                raise ValueError('catalogue offset must be a nonnegative integer')
            library_metadata._search_terms(query)
            result = cache.invoke('catalogue', dict(query=None if candidate_id else query or None,
                candidate_id=candidate_id or None,offset=0 if candidate_id else offset), version(),
                lambda: library_metadata._source_root(),
                lambda: library_metadata.discover(candidate_id or None,
                    query=None if candidate_id else query or None,
                    offset=0 if candidate_id else offset, index_root=shared.cache() / 'indexes' / version()))
            if 'item' in result:
                result['item'] = catalogue_detail(result['item'], query, offset)
        except (ValueError, FileNotFoundError) as error:
            return dict(status='invalid_request' if isinstance(error, ValueError)
                        else 'source_unavailable', reason=str(error))
        (directory / 'tools').mkdir(parents=True, exist_ok=True)
        reference = uuid.uuid4().hex
        result['metadata_stamp'] = version()
        if 'item' not in result and offset == 0:
            result['published_products'] = method_action(single_agent_dataset.published_daily_catalogue)
        write_json(directory / 'tools' / (reference + '.json'), result)
        if 'item' in result:
            return dict(reference=reference, metadata_reused=result.get('reused',False),
                        **result['item'])
        return dict(reference=reference, reused=result.get('reused',False),
            next_action=result.get('next_action','Inspect a candidate or refine the search'),
            **({'published_products': result['published_products']} if 'published_products' in result else {}),
            **{key: result[key] for key in ('items', 'page', 'catalogue_version')})
    @tool
    def check_coverage(candidate_id: str, symbol_field: str, date_field: str,
                       start: str, end: str, symbols: list[str] | None = None,
                       timestamp_transform: dict | None = None,
                       note: str | None = None) -> dict:
        """Read actual object/date keys locally to check coverage, without reading metric values.

        Choose fields from metadata. Omitted/null symbols selects all objects in
        this source/date interval; a list selects exact keys, [] selects none.
        Date interval uses ISO YYYY-MM-DD.
        Integer timestamps require timestamp_transform with unit and timezone per source definition.
        unit: seconds/milliseconds/microseconds/nanoseconds; timezone: valid IANA timezone.
        There is no basis mode or evidence-text field to fill.
        """
        save_note(note)
        try:
            result = cache.invoke('coverage', dict(candidate_id=candidate_id,
                symbol_field=symbol_field,date_field=date_field,symbols=symbols,
                start=start,end=end,timestamp_transform=timestamp_transform),
                seal([version(),authority(candidate_id)]), lambda: authority(candidate_id), lambda: single_agent_tools.coverage(candidate_id,
                    symbol_field,date_field,symbols,start,end,timestamp_transform))
        except (ValueError, FileNotFoundError) as error:
            return dict(status='invalid_request', reason=str(error))
        except pa.ArrowException as error:
            return dict(status='platform_error', reason='Columnar reader failed',
                        error_type=type(error).__name__)
        (directory / 'tools').mkdir(parents=True, exist_ok=True)
        write_json(directory / 'tools' / (uuid.uuid4().hex + '.json'), result)
        return result

    @tool
    def submit_plan(dataset_handle: str, research_purpose: str,
                    limitations: list[str], note: str | None = None) -> dict:
        """Submit the actual current executable method for explicit user review and start.

        First prepare_dataset and trial_method. Platform captures current Python
        files, successful trial, runtime and selected inputs. Give research purpose
        and known limitations. Submission grants no authority. Code changes require
        another trial and current plan.
        """
        save_note(note)
        return method_action(lambda: single_agent_execution.publish(directory, project,
            dataset_handle, research_purpose, limitations))
    @tool
    def review_execution() -> dict:
        """Check current execution artifacts and their declared structures without recalculation.

        Checks program/input/output consistency and integrity, not scientific validity. Use native file and execute tools to read numerical results under /results.
        Use this after user-authorized execution to review and deliver the result.
        """
        try:
            return single_agent_execution.review(directory)
        except (ValueError, FileNotFoundError) as error:
            return dict(status='not_ready', reason=str(error))
    return [catalogue, check_coverage, published_daily_catalogue, prepare_dataset, method_capabilities,
            trial_method, submit_plan, review_execution, remember, recall]


def run(directory, text=None, *, event=None, model=None):
    require_runtime()
    directory.mkdir(parents=True, exist_ok=True)
    work = CurrentWork(directory)
    work.receive(text)
    model = model or work.value.get('model', 'deepseek-flash')
    if model not in {'deepseek-flash', 'deepseek-v4-pro'}:
        raise ValueError('Unsupported research model')
    route = model_channel.configured_route(thinking=model == 'deepseek-v4-pro')
    work.event = event
    pending_path = directory / 'pending-request.json'
    pending = json.loads(pending_path.read_text(encoding='utf-8')) if pending_path.exists() else {}
    if pending.get('request'):
        prior = directory / 'requests' / (pending['request'] + '.json')
        if not prior.exists() or json.loads(prior.read_text(encoding='utf-8'))['state'] != 'returned':
            raise RuntimeError('Original model request outcome unknown; reconcile before continuing')
        write_json(pending_path, dict(request=None))
    work.value['model'] = model
    work.save()

    def send_packet(packet):
        request = seal(dict(model=route['model'], packet=packet))
        path = directory / 'requests' / (request + '.json')
        if path.exists():
            saved = json.loads(path.read_text(encoding='utf-8'))
            if saved['state'] != 'returned':
                raise RuntimeError('Original model request outcome unknown; reconcile before continuing')
            reply = saved['reply']
        else:
            def reserve():
                # Exclusive creation precedes the provider send; an unknown stays pending.
                path.parent.mkdir(parents=True, exist_ok=True)
                write_json(pending_path, dict(request=request))
                with path.open('x', encoding='utf-8') as stream:
                    json.dump(dict(state='unknown', packet=packet), stream, ensure_ascii=False)
            reply = model_channel.send_once(route, packet, None, before_send=reserve,
                build_messages=lambda value: value, native_request=True)
            write_json(path, dict(state='returned', packet=packet, reply=reply))
            write_json(pending_path, dict(request=None))
        return reply

    def call_model(messages, tools):
        packet = dict(messages=messages, tools=tools, tool_choice='auto',
                      extra_body={'thinking': {'type': 'enabled'}}, reasoning_effort='high',
                      max_tokens=route['max_output'])
        malformed = set()
        while True:
            reply = send_packet(packet)
            reasoning = reply.get('provider_message', {}).get('reasoning_content')
            if reply.get('ui_thinking_enabled', True) and not isinstance(reasoning, str):
                raise ValueError('Thinking response missing reasoning_content')
            try:
                parsed = normalize_response(dict(content=reply['content'],
                    tool_calls=reply.get('tool_calls') or []), tools)
            except json.JSONDecodeError as error:
                # No argument repair or execution. Return the paid original to the
                # model with paired tool diagnostics, as a normal tool-error turn.
                calls = reply.get('tool_calls') or []
                signature = seal([call['function'] for call in calls])
                if signature in malformed:
                    raise RuntimeError('Repeated unchanged malformed tool arguments; no tool executed') from error
                malformed.add(signature)
                original = dict(role='assistant',content=reply['content'],reasoning_content=reasoning,
                    tool_calls=[{k:c[k] for k in ('id','type','function')} for c in calls])
                feedback = dict(status='invalid_request', error_type='invalid_json_arguments',
                    detail=error.msg, character=error.pos, executed=False,
                    scope='Entire batch rejected; resubmit complete valid JSON arguments. No tools executed.')
                packet = dict(packet, messages=[*packet['messages'], original,
                    *[dict(role='tool',tool_call_id=c['id'],content=json.dumps(feedback)) for c in calls]])
                continue
            return AIMessage(**parsed, additional_kwargs={'reasoning_content': reasoning})

    with closing(connect_local_engine()) as client, sqlite3.connect(directory / 'checkpoint.sqlite', check_same_thread=False) as db:
        project = Project(directory, client, environment())
        work.project = project
        result = method_harness.run(thread_id=directory.name, checkpointer=SqliteSaver(db),
            call_model=call_model, tools=research_tools(directory, project), system_prompt=PROMPT,
            profile=method_harness.RESEARCH_PROFILE, backend=project.backend,
            select_messages=work.select,
            messages=[{'role': 'user', 'content': text}] if text else
                     ([{'role': 'system', 'content': event}] if event else None))
        project.sync()
        issue = diagnostic(directory)
        status_path = directory / 'diagnostic.json'
        previous = json.loads(status_path.read_text(encoding='utf-8')) if status_path.exists() else {}
        if issue and previous.get('issue') != issue:
            write_json(status_path, dict(issue=issue))
            work.event = issue
            work.tool_turn_start = None
            result = method_harness.run(
                thread_id=directory.name, checkpointer=SqliteSaver(db), call_model=call_model,
                tools=research_tools(directory, project), system_prompt=PROMPT, select_messages=work.select,
                profile=method_harness.RESEARCH_PROFILE, backend=project.backend,
                messages=[{'role': 'system', 'content': issue}])
        project.sync()
        if not diagnostic(directory):
            write_json(status_path, dict(issue=None))
        state = current_state(directory)
        delivery = None
        if state['reviewed']:
            delivery = single_agent_execution.current_review(directory)['binding']
        answer = public_reply(result['messages'])
        write_json(directory / 'current.json', dict(answer=answer,
                   files=result.get('files', {}), delivered_execution=delivery))
        return answer


def public_reply(messages):
    """Present this SDK turn's public text in order, including text beside tools."""
    start = next((index + 1 for index in range(len(messages) - 1, -1, -1)
                  if messages[index].type in {'human', 'system'}), 0)
    return '\n\n'.join(message.content for message in messages[start:]
                       if message.type == 'ai' and isinstance(message.content, str) and message.content.strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session', required=True)
    parser.add_argument('--question-file', type=Path)
    parser.add_argument('--message-file', type=Path)
    parser.add_argument('--model', choices=['deepseek-flash', 'deepseek-v4-pro'])
    args = parser.parse_args()
    if not args.session.isascii() or not args.session.replace('-', '').isalnum():
        parser.error('session must use ASCII letters, digits or hyphens')
    directory = ROOT / args.session
    text = args.question_file.read_text(encoding='utf-8') if args.question_file else None
    if text and (directory / 'checkpoint.sqlite').exists():
        parser.error('existing session must resume without repeating its question')
    if not text and not (directory / 'checkpoint.sqlite').exists():
        parser.error('new session requires a question file')
    if args.message_file:
        if text or not (directory / 'checkpoint.sqlite').exists():
            parser.error('follow-up requires an existing session')
        text = args.message_file.read_text(encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    print(run(directory, text, model=args.model))


if __name__ == '__main__':
    main()

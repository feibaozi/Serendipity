"""Deep Agents runtime for one authorized method task."""

from collections.abc import Callable, Sequence

from deepagents import GeneralPurposeSubagentProfile, HarnessProfile, create_deep_agent, register_harness_profile
from langchain.agents.middleware import TodoListMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, convert_to_openai_messages
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.errors import GraphRecursionError
from langsmith import tracing_context

_PROFILE = 'research_lab:method_runtime'
_STEPS_PER_WINDOW = 128

register_harness_profile(_PROFILE, HarnessProfile(
    general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
    excluded_tools=frozenset({'execute', 'task'}),
))

# Apply concise contracts only to the single-agent research application.
# The archived team harness retains its own tool descriptions and permissions.
RESEARCH_PROFILE = 'research_lab:single_agent_runtime'
register_harness_profile(RESEARCH_PROFILE, HarnessProfile(
    general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
    excluded_middleware=frozenset({'SummarizationMiddleware'}),
    excluded_tools=frozenset({'task'}),
    tool_description_overrides={
        'ls': 'List files and directories in the task workspace at an absolute path.',
        'read_file': 'Read a workspace file. Use offset and limit for paginated text; binary files return encoded content.',
        'write_file': 'Create or overwrite a workspace file with UTF-8 text. Parent directories are created.',
        'edit_file': 'Replace exact old_string in a workspace file. It must be unique unless replace_all is true.',
        'delete': 'Delete a workspace file or directory. Directory deletion is recursive.',
        'glob': 'Find workspace paths matching a glob pattern under path.',
        'grep': 'Search workspace files for a literal pattern, optionally restricted by path and glob.',
        'catalogue': 'Search QDC metadata. Without candidate_id search tables; with it search fields. Space-separated terms all match. Empty query lists entries. Ten per page via offset. Metadata declarations are not observed coverage; a partial page does not prove absence.',
        'check_coverage': 'Read only actual object/date keys, not metrics. Omitted/null symbols selects all objects in the selected source/date range; a list selects exact keys, [] selects none. Use ISO dates. Integer epochs require timestamp_transform with unit and IANA timezone.',
        'prepare_dataset': 'Prepare input selections and schemas, not metric values. Each alias maps to {candidate_id,symbol_field,date_field,start,end,columns,symbols?}; columns maps logical names to source fields. Omitted/null symbols selects all objects in this source/date range; a list selects exact keys, [] selects none. Dates are ISO; integer epochs need timestamp_transform {unit,timezone}. Returns dataset_handle and schemas; real copies enter only approved execution.',
        'execute': 'Run a shell command for methods, synthetic samples and saved-result analysis in the isolated Linux workspace. Real input copies are absent. /context and /results are read-only, /library holds shared research files, /workspace is writable. No network, source-library mounts or credentials. Physical resource budgets apply.',
        'method_capabilities': 'Read the Python entrypoint, installed libraries and physical resource budgets on demand.',
        'trial_method': 'Run current /workspace/method/method.py run(inputs, output_dir) in a fresh synthetic container. inputs maps aliases to invented workspace files/directories; optional assertions names your Python check file with inputs/output_dir globals. Original errors and synthetic outputs are readable. Identical successful trial is reused. Revise files using native tools.',
        'submit_plan': 'Submit current Python project and prepared dataset for user review. Requires a successful current-code trial with matching aliases. Give research_purpose and limitations; platform captures code, runtime and selected inputs. Submission does not authorize formal computation.',
        'review_execution': 'Check saved current execution integrity and structures without recalculation. Not independent scientific validation.',
        'remember': 'Save the current concise research judgment. Optional task replaces the complete effective task. No need to copy tool status; note is also accepted by research tools.',
        'recall': 'Read a saved tool result by its 32-character reference. Plan IDs are not tool references. Current plan and execution status are already available.',
    },
))


class GuardedMethodModel(BaseChatModel):
    """Send every SDK model request through the platform's guarded transport."""

    call_model: Callable
    select_messages: Callable | None = None
    model_name: str = _PROFILE
    tool_schemas: list[dict] = []

    @property
    def _llm_type(self):
        return 'research_lab_method_runtime'

    def bind_tools(self, tools, **kwargs):
        schemas = [convert_to_openai_tool(item) for item in tools]
        return self.model_copy(update={'tool_schemas': schemas})

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        selected = self.select_messages(messages) if self.select_messages else messages
        outgoing = convert_to_openai_messages(selected)
        for original, serialized in zip(selected, outgoing, strict=True):
            if original.type == 'ai' and 'reasoning_content' in original.additional_kwargs:
                serialized['reasoning_content'] = original.additional_kwargs['reasoning_content']
        reply = self.call_model(outgoing, self.tool_schemas)
        if not isinstance(reply, AIMessage):
            raise TypeError('guarded method transport must return an AIMessage')
        return ChatResult(generations=[ChatGeneration(message=reply)])


def _graph(*, checkpointer, call_model, tools, system_prompt, select_messages=None,
           profile=_PROFILE, backend=None):
    if profile == RESEARCH_PROFILE and backend is None:
        raise PermissionError('Research Python tools require an isolated backend')
    todos = (TodoListMiddleware(tool_description='Replace current todos with content and status: pending, in_progress or completed.')
             if profile == RESEARCH_PROFILE else TodoListMiddleware())
    return create_deep_agent(
        model=GuardedMethodModel(call_model=call_model, select_messages=select_messages,
                                 model_name=profile), tools=list(tools),
        system_prompt=system_prompt, backend=backend, checkpointer=checkpointer,
        middleware=[todos],
    )


def read_checkpoint(*, thread_id, checkpointer, call_model, tools, system_prompt):
    """Read fully reconstructed SDK state, including delta-backed messages."""
    with tracing_context(enabled=False):
        graph = _graph(checkpointer=checkpointer, call_model=call_model, tools=tools, system_prompt=system_prompt)
        return graph.get_state({'configurable': {'thread_id': thread_id}}).values


def read_completed_checkpoint(*, thread_id, checkpointer, call_model, tools, system_prompt):
    """Read a completed SDK snapshot without running a graph node or side effect."""
    if not thread_id or checkpointer is None:
        raise ValueError('task thread and checkpoint storage are required')
    with tracing_context(enabled=False):
        graph = _graph(checkpointer=checkpointer, call_model=call_model, tools=tools, system_prompt=system_prompt)
        snapshot = graph.get_state({'configurable': {'thread_id': thread_id}})
        return snapshot.values if snapshot.values and not snapshot.next else None


def run(*, thread_id: str, checkpointer, call_model: Callable, tools: Sequence[BaseTool],
        system_prompt: str, messages=None, select_messages=None, profile=_PROFILE, backend=None):
    """Run or resume one task using SDK-managed tools and persistent state.

    Pass messages only for a new task or deliberate new user/leader input.
    Resume with messages=None after interruption. The caller supplies persistent
    checkpoint storage in production and guards model and tool side effects.
    Model and tool exceptions propagate without a retry here.
    """
    if not thread_id or checkpointer is None:
        raise ValueError('task thread and checkpoint storage are required')
    with tracing_context(enabled=False):
        graph = _graph(checkpointer=checkpointer, call_model=call_model, tools=tools,
                       system_prompt=system_prompt, select_messages=select_messages,
                       profile=profile, backend=backend)
        config = {'configurable': {'thread_id': thread_id}, 'recursion_limit': _STEPS_PER_WINDOW,
                  'max_concurrency': 1}
        inputs = {'messages': messages} if messages is not None else None
        while True:
            try:
                return graph.invoke(inputs, config=config, durability='sync')
            except GraphRecursionError:
                # Scheduler windows impose no total research-call limit.
                inputs = None

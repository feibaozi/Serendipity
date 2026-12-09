"""Named experimental recipes bound to an authorized role's task journal."""

from typing import Annotated

from pydantic import Field, ValidationError

from . import prototype
from .planning import canonical, seal


ToolVersion = Annotated[str, Field(pattern=r'^task_tool:[a-f0-9]{64}$')]
PrototypeRef = Annotated[str, Field(pattern=r'^prototype:[a-f0-9]{64}$')]


class Definition(prototype.Contract):
    name: prototype.Name
    inputs: list[prototype.Name] = Field(min_length=1, max_length=prototype.INPUT_LIMITS['max_tables'])
    steps: list[prototype.Step] = Field(min_length=1, max_length=prototype.INPUT_LIMITS['max_steps'])
    output: prototype.Name
    parent_version: ToolVersion | None = None


class Sample(prototype.Contract):
    purpose: prototype.Text
    decision_use: prototype.Text
    revision_reason: prototype.Text
    tables: dict[prototype.Name, prototype.Table] = Field(
        min_length=1, max_length=prototype.INPUT_LIMITS['max_tables']
    )
    expectation: prototype.Expectation
    parent_prototype: PrototypeRef | None = None


def _validate_definition(definition):
    if len(definition.inputs) != len(set(definition.inputs)):
        raise ValueError('tool input names must be distinct')
    supported = prototype.supported_operations()
    for step in definition.steps:
        if (step.operation, step.operator_version) not in supported:
            raise ValueError(f'unsupported tool operation: {step.operation}')

    # Validate the graph and operator parameters through the existing parser.
    # These empty tables are never saved, evaluated or shown to a role.
    empty = dict(columns=[dict(name='placeholder', dtype='label', meaning='Validation placeholder')], rows=[])
    prototype.validate(dict(purpose='Define task tool', decision_use='Validate tool contract',
        revision_reason='Validate tool definition', tables={name: empty for name in definition.inputs},
        steps=[step.model_dump() for step in definition.steps], output=definition.output,
        parent_prototype=None, expectation=dict(table=empty, keys=[], order='row',
                                               comparison=dict(mode='exact', rtol=0.0, atol=0.0))))


def _body(task_id, author, definition):
    if not task_id or not author:
        raise ValueError('tool must belong to a task and its author')
    return dict(task_id=task_id, author=author, definition=definition.model_dump())


def define(task_id, author, raw, *, parent=None):
    """Prepare the immutable artifact to save in the caller's durable journal."""
    definition = Definition.model_validate(raw)
    _validate_definition(definition)
    if definition.parent_version is not None or parent is not None:
        previous = require(task_id, author, parent)
        if parent['version'] != definition.parent_version or previous.name != definition.name:
            raise ValueError('tool parent must match the selected version and name')
    body = _body(task_id, author, definition)
    return dict(body, version='task_tool:' + seal(body))


def require(task_id, author, artifact):
    """Verify a version loaded from the authorized journal by the caller."""
    if not isinstance(artifact, dict) or set(artifact) != {'task_id', 'author', 'definition', 'version'}:
        raise ValueError('task tool artifact is missing or invalid')
    if artifact['task_id'] != task_id or artifact['author'] != author:
        raise ValueError('tool version belongs to a different task or author')
    definition = Definition.model_validate(artifact['definition'])
    body = _body(task_id, author, definition)
    if artifact != dict(body, version='task_tool:' + seal(body)):
        raise ValueError('tool version does not match its saved definition')
    return definition


def prepare(task_id, author, artifact, raw_sample):
    """Resolve the selected tool version and validate a role's new sample."""
    definition = require(task_id, author, artifact)
    sample = Sample.model_validate(raw_sample)
    if set(sample.tables) != set(definition.inputs):
        raise ValueError('sample tables must match the selected tool input names')
    return prototype.validate(dict(sample.model_dump(),
        steps=[step.model_dump() for step in definition.steps], output=definition.output))


def prepare_intent(task_id, author, artifacts, intent):
    """Resolve one explicit saved-tool call without guessing or repairing inputs."""
    required = {'op', 'tool_version', 'sample'}
    if (intent.get('op') != 'prototype_run' or not required <= set(intent)
            or set(intent) - required - {'method_design'}):
        raise prototype.PrototypeError('task_tool_call_fields')
    version = intent['tool_version']
    if not isinstance(version, str) or version not in artifacts:
        raise prototype.PrototypeError('task_tool_version', ['tool_version'])
    return prepare(task_id, author, artifacts[version], intent['sample'])


def invocation_feedback(error):
    """Render safe paths and numeric constraints, never rejected sample values."""
    issues = prototype._safe_errors(error)
    if isinstance(error, ValidationError):
        for issue, original in zip(issues, error.errors(include_input=False, include_url=False)):
            issue['path'] = ['sample', *issue['path']]
            issue['code'] = original['type']
            bounds = {key: value for key, value in original.get('ctx', {}).items()
                      if key in ('max_length', 'min_length', 'actual_length') and type(value) is int}
            if bounds:
                issue['constraints'] = bounds
    return 'Task tool invocation rejected: ' + canonical(dict(
        issues=issues,
        saved_tool_request=dict(required=['op', 'tool_version', 'sample'], optional=['method_design']),
        inline_request=dict(required=['op', 'prototype'], optional=['method_design']),
        tool_version_format='Use the exact task_tool:<sha256> version returned by prototype_define.'))

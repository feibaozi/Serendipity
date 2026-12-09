"""Compile a lead's concrete assignments into version-bound task identities."""
from collections.abc import Mapping
from graphlib import CycleError, TopologicalSorter
import json
import re
from typing import Literal

from pydantic import Field, model_validator

from app.research_lab.chain_budget import RESEARCH_CONTINUATION_POLICY, TRIAL_DISPATCH_POLICIES
from app.research_lab.planning import Contract, canonical, seal


class TaskJob(Contract):
    task_ref: str = Field(min_length=1)
    role: Literal["data", "method", "clarification", "challenge", "display", "observer", "custodian"]
    goal: str = Field(min_length=1)
    completion_criteria: str = Field(min_length=1)
    refs: list[str] = Field(min_length=1)
    depends_on: list[str]


class MetadataDecision(Contract):
    initial_answer: str = Field(min_length=1)
    minimum_delivery: str = Field(min_length=1)
    assignments: list[TaskJob] = Field(min_length=1)


METHOD_VALIDATION_POLICY = 'method_validation_v1'
METHOD_VALIDATION_POLICIES = (METHOD_VALIDATION_POLICY, RESEARCH_CONTINUATION_POLICY)


class MethodTaskJob(TaskJob):
    method_delivery: Literal['candidate', 'validated_method'] | None

    @model_validator(mode='after')
    def require_method_delivery(self):
        if (self.role == 'method') != (self.method_delivery is not None):
            raise ValueError('method delivery is required exactly for method assignments')
        return self


DEPENDENCY_PROTOCOL = 'task_dependency_conditions_v1'


class ReviewedTaskJob(TaskJob):
    review_dependencies: list[str] = Field(default_factory=list)

    @model_validator(mode='after')
    def review_subset(self):
        if (len(set(self.review_dependencies)) != len(self.review_dependencies)
                or set(self.review_dependencies) - set(self.depends_on)):
            raise ValueError('review dependencies must be distinct edges of the same task graph')
        return self


class ReviewedMethodTaskJob(MethodTaskJob, ReviewedTaskJob):
    pass


class ReviewedMetadataDecision(MetadataDecision):
    assignments: list[ReviewedTaskJob] = Field(min_length=1)


class MethodMetadataDecision(MetadataDecision):
    assignments: list[MethodTaskJob] = Field(min_length=1)


class ReviewedMethodMetadataDecision(MetadataDecision):
    assignments: list[ReviewedMethodTaskJob] = Field(min_length=1)


def dependency_decision_contract(materials):
    return ReviewedMethodMetadataDecision if has_method_validation_policy(materials) else ReviewedMetadataDecision


def decision_contract(materials):
    return MethodMetadataDecision if has_method_validation_policy(materials) else MetadataDecision


class MetadataDependencyCycle(ValueError):
    """The lead's concrete tasks have a circular dependency."""


class MetadataReferenceRejected(ValueError):
    """A received assignment cites materials outside the current release."""


class RetiredReviewDependency(ValueError):
    def __init__(self, field, index):
        self.path = [field, index, 'review_dependencies']
        super().__init__('review_dependencies is retired; wait for the peer reply with depends_on, or assign follow-up work in the next research round')


def reject_review_dependencies(raw, field):
    if isinstance(raw, dict):
        for index, task in enumerate(raw.get(field, [])):
            if isinstance(task, dict) and 'review_dependencies' in task:
                raise RetiredReviewDependency(field, index)


def effective_dispatch_policy(materials):
    """Read a work-contract declaration; its actual source is proved by transport."""
    if isinstance(materials, Mapping) and 'team_capabilities' in materials:
        raw = materials['team_capabilities']
        if not isinstance(raw, str):
            raise ValueError('team capabilities must be a JSON material')
        try:
            capabilities = json.loads(raw)
        except ValueError as exc:
            raise ValueError('invalid team capabilities JSON') from exc
        if (not isinstance(capabilities, dict)
                or set(capabilities) != {'dispatch_policy', 'role_design', 'authorized_to_execute'}
                or capabilities['dispatch_policy'] != RESEARCH_CONTINUATION_POLICY
                or capabilities['role_design'] is not True
                or capabilities['authorized_to_execute'] is not False):
            raise ValueError('invalid team capabilities material')
        return capabilities['dispatch_policy']
    if isinstance(materials, Mapping) and 'work_contract' in materials:
        raw = materials['work_contract']
        if not isinstance(raw, str):
            raise ValueError('work contract must be a JSON material')
        try:
            contract = json.loads(raw)
        except ValueError as exc:
            raise ValueError('invalid work contract JSON') from exc
        expected = {'protocol', 'dispatch_policy', 'permission_binding', 'purpose', 'authorized_to_execute'}
        if (not isinstance(contract, dict) or set(contract) != expected
                or contract['protocol'] != 'team_work_contract_v1'
                or contract['dispatch_policy'] != RESEARCH_CONTINUATION_POLICY
                or not isinstance(contract['permission_binding'], str)
                or re.fullmatch(r'[0-9a-f]{64}', contract['permission_binding']) is None
                or contract['purpose'] != 'same_question_contract_reassessment'
                or contract['authorized_to_execute'] is not False):
            raise ValueError('invalid same-question work contract')
        return contract['dispatch_policy']
    if not isinstance(materials, Mapping) or not isinstance(materials.get('dataset'), str):
        return None
    try:
        directory = json.loads(materials['dataset'])
    except ValueError:
        return None
    return directory.get('dispatch_policy') if isinstance(directory, dict) else None


def has_method_validation_policy(materials):
    """Recognize the explicit policies that require method delivery and trial evidence."""
    return effective_dispatch_policy(materials) in METHOD_VALIDATION_POLICIES


def has_trial_dispatch_policy(materials):
    """Use the immutable policy carried by a project's reviewed projection."""
    return effective_dispatch_policy(materials) in TRIAL_DISPATCH_POLICIES


def compile_jobs(question, raw, *, review_version, allowed_refs=None, historical=False):
    if not historical or isinstance(allowed_refs, Mapping) and 'intent_confirmation' in allowed_refs:
        reject_review_dependencies(raw, 'assignments')
    annotated = isinstance(raw, dict) and any('review_dependencies' in task for task in raw.get('assignments', []) if isinstance(task, dict))
    model = dependency_decision_contract(allowed_refs) if annotated else decision_contract(allowed_refs)
    decision = model.model_validate(raw)
    if (not isinstance(review_version, str) or not review_version.strip()
            or not question.strip() or not decision.initial_answer.strip()
            or not decision.minimum_delivery.strip()):
        raise ValueError("current question and review version required")
    by_ref = {task.task_ref: task for task in decision.assignments}
    if len(by_ref) != len(decision.assignments):
        raise ValueError("duplicate task reference")
    identities = {ref: seal([review_version, seal(raw), ref]) for ref in by_ref}
    assignments = []
    allow_trials = has_trial_dispatch_policy(allowed_refs)
    for task in decision.assignments:
        if not all(value.strip() for value in (task.task_ref, task.goal, task.completion_criteria)):
            raise ValueError("task goal and completion criteria required")
        if (len(set(task.refs)) != len(task.refs) or any(not ref.strip() for ref in task.refs)
                or (allowed_refs is not None and set(task.refs) - set(allowed_refs) - {"_question"})):
            raise MetadataReferenceRejected("invalid task material references")
        if (task.task_ref in task.depends_on or set(task.depends_on) - by_ref.keys()
                or len(set(task.depends_on)) != len(task.depends_on)):
            raise ValueError("invalid task dependency")
        if (effective_dispatch_policy(allowed_refs) != "research_continuation_v1"
                and any(set(by_ref[parent].refs) - set(task.refs) - {"_question"} for parent in task.depends_on)):
            raise ValueError("dependency outside visible material scope")
        local = allowed_refs is not None and "intraday_catalogue" in allowed_refs and "intraday_catalogue" in task.refs
        boundary = ("可用角色工具做获准的本地只读核查，只接收回执摘要，不执行研究计算。"
                    if local else "仅审所给材料和口径，不读取未授权数据行、不执行研究计算。")
        if allow_trials:
            boundary += ('若样例能帮助判断方法或工具，可在职责内自主定义合成输入、预期和失败判据，'
                         '经受控原型工具试跑、修订或请同事复查。合成试跑不读取正式数据，也不构成正式计算或观测。')
        identity = identities[task.task_ref]
        assignment = canonical(dict(task_id=identity, goal=task.goal,
                                    completion_criteria=task.completion_criteria, boundary=boundary,
                                    **(dict(method_delivery=task.method_delivery) if isinstance(task, MethodTaskJob) else {})))
        assignments.append(dict(task_id=identity, task_ref=task.task_ref, role=task.role,
                                goal=task.goal, completion_criteria=task.completion_criteria,
                                assignment=assignment, refs=task.refs,
                                depends_on=[identities[parent] for parent in task.depends_on],
                                **(dict(review_dependencies=[identities[parent] for parent in task.review_dependencies])
                                   if isinstance(task, ReviewedTaskJob) else {})))
    try:
        tuple(TopologicalSorter({task["task_id"]: task["depends_on"] for task in assignments}).static_order())
    except CycleError as exc:
        raise MetadataDependencyCycle("assigned tasks require each other's return") from exc
    return dict(initial_answer=decision.initial_answer, minimum_delivery=decision.minimum_delivery,
                assignments=assignments)

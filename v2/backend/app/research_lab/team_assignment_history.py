"""Read-only decoding of sealed pre-simplification owner assignments.

No writer, model dispatch or application entry point is provided here.
"""
from pydantic import Field, model_validator
from app.api.research_metadata_jobs import MethodTaskJob, ReviewedMethodTaskJob
from .planning import Contract, seal
from . import team_dispatch as team
from typing import Literal

TaskDueWait = team.TaskDueWait
TaskPeerWait = team.TaskPeerWait
TaskPrototypeWait = team.TaskPrototypeWait

PROGRESS_GUIDANCE = """当前任务尚未达到完成判据时，可独立返回 task_progress 保存自己的工作记录：写清本次已做什么、
证据、未决项、接下来的不同办法及其如何改变决定。next_action=continue 继续原任务，
wait 时用 wait_for={kind:"due",at:UTC时刻,purpose:检查目的} 登记到期检查，
或用 wait_for={kind:"peer",request_id:己方已有请求标识} 等待具体回信；不能猜测未生成的请求标识。
没有变化也没有新办法时保留等待，不能反复换措辞请求续办。
任务阶段完成时按本角色原合同交件，交负责人审阅。
具体疑点需要另一职责帮助时，可独立返回 ask_role，说明问题、所需职责、资料引用及不同答复的用途。
continuation=null 等待答复；有独立工作时在 continuation 保存 next_action=continue 的具体办法。
收到 peer 回信后自行判断怎样使用，可继续研究、再次求助或交件。协助答复只支持其说明的范围。
跨任务依赖冲突、影响既定交付的优先级争用或重复无进展时，可独立返回 coordination_request，
具体写 requirement、impact，related_task_ids 只能从 assignment.team_tasks 的既有任务标识选择，
refs 只引用当前可见材料；当前步骤暂停，等待负责人协调，独立同事继续工作。"""
class TaskProgress(Contract):
    summary: str = Field(min_length=1)
    evidence_refs: list[str]
    unresolved: str = Field(min_length=1)
    next_action: Literal["continue", "wait"]
    approach: str = Field(min_length=1)
    decision_use: str = Field(min_length=1)
    wait_for: TaskDueWait | TaskPeerWait | None

    @model_validator(mode="after")
    def useful_action(self):
        if not all(value.strip() for value in (self.summary, self.unresolved, self.approach, self.decision_use)):
            raise ValueError("task progress requires a concrete unresolved issue and approach")
        if (self.next_action == "wait") != (self.wait_for is not None):
            raise ValueError("only waiting progress requires a wait condition")
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("duplicate task progress evidence")
        return self


class SpecialistProgress(TaskProgress):
    wait_for: TaskDueWait | TaskPeerWait | TaskPrototypeWait | None


class AskRole(Contract):
    role: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=1200)
    decision_use: str = Field(min_length=1, max_length=1200)
    refs: list[str] = Field(min_length=1, max_length=16)
    continuation: TaskProgress | None

    @model_validator(mode="after")
    def scoped_action(self):
        if (self.role not in team.TARGET or not self.question.strip() or not self.decision_use.strip()
                or len(self.refs) != len(set(self.refs))):
            raise ValueError("peer request requires a registered role and a concrete question")
        if self.continuation is not None and self.continuation.next_action != "continue":
            raise ValueError("peer continuation must describe independent work")
        return self


class AssignWork(Contract):
    reason: str = Field(min_length=1)
    approach: str = Field(min_length=1)
    decision_use: str = Field(min_length=1)
    tasks: list[MethodTaskJob] = Field(min_length=1)
    continuation: TaskProgress | None = None

    @model_validator(mode='after')
    def concrete_work(self):
        if not all(value.strip() for value in (self.reason, self.approach, self.decision_use)):
            raise ValueError('assigned work requires a concrete reason, approach and decision use')
        refs = [task.task_ref for task in self.tasks]
        if len(refs) != len(set(refs)):
            raise ValueError('duplicate assigned task reference')
        if self.continuation is not None and self.continuation.next_action != 'continue':
            raise ValueError('assigned work continuation must continue independent owner work')
        for task in self.tasks:
            if (not all(value.strip() for value in (task.task_ref, task.goal, task.completion_criteria))
                    or len(task.refs) != len(set(task.refs)) or any(not ref.strip() for ref in task.refs)
                    or len(task.depends_on) != len(set(task.depends_on))):
                raise ValueError('assigned task requires a concrete unique contract')
        return self


class ReviewedAssignWork(AssignWork):
    tasks: list[ReviewedMethodTaskJob] = Field(min_length=1)



def task_body(decision, identity, task):
    return dict(task_id=identity,goal=task['goal'],completion_criteria=task['completion_criteria'],
        approach=decision['approach'],decision_use=decision['decision_use'],
        boundary='仅在获准材料与角色职责内独立研究；方法角色自行决定方法、合成检验及失败判据，不执行正式研究计算。',
        method_delivery=task['method_delivery'])


def fingerprint(scope, decision, signatures):
    return seal(dict(input_scope={key:scope[key] for key in ('materials','source_versions')},
        approach=decision['approach'],decision_use=decision['decision_use'],tasks=sorted(signatures)))


class SlimAssignWork(Contract):
    """Sealed owner_assign_work_v2 before the progress protocol was simplified."""
    reason: str = Field(min_length=1)
    tasks: list[MethodTaskJob] = Field(min_length=1)
    continuation: TaskProgress | None = None


    @model_validator(mode='after')
    def concrete_work(self):
        if not self.reason.strip():
            raise ValueError('assigned work requires a concrete reason')
        refs = [task.task_ref for task in self.tasks]
        if len(refs) != len(set(refs)):
            raise ValueError('duplicate assigned task reference')
        if self.continuation is not None and self.continuation.next_action != 'continue':
            raise ValueError('assigned work continuation must continue independent owner work')
        for task in self.tasks:
            if (not all(value.strip() for value in (task.task_ref, task.goal, task.completion_criteria))
                    or len(task.refs) != len(set(task.refs)) or any(not ref.strip() for ref in task.refs)
                    or len(task.depends_on) != len(set(task.depends_on))):
                raise ValueError('assigned task requires a concrete unique contract')
        return self

class ReviewedSlimAssignWork(SlimAssignWork):
    tasks: list[ReviewedMethodTaskJob] = Field(min_length=1)

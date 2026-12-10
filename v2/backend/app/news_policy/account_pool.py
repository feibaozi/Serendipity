"""Bounded independent-account leases; no model I/O or database ownership."""
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
import threading
import time
from uuid import uuid4
from app.shared.llm.observation import emit, resource, register_resource


@dataclass(frozen=True)
class AccountLimit:
    account_id: str
    concurrency: int
    requests_per_second: int | None = None
    tokens_per_second: int | None = None

    def __post_init__(self):
        if not self.account_id.strip():
            raise ValueError('account_id_required')
        for value in (self.concurrency, self.requests_per_second, self.tokens_per_second):
            if value is not None and (type(value) is not int or value <= 0):
                raise ValueError('positive_integer_limit_required')


class AccountPool:
    def __init__(self, limits, *, provider=None):
        self.provider=provider
        self.limits = tuple(limits)
        if not self.limits or len({x.account_id for x in self.limits}) != len(self.limits):
            raise ValueError('unique_independent_accounts_required')
        self.condition = threading.Condition()
        self.active = [0] * len(self.limits)
        self.windows = [deque() for _ in self.limits]
        self.waiters = deque()
        self.cursor = 0
        self.observation_id=uuid4().hex
        self.occupied=[set() for _ in self.limits]

    def register(self):
        register_resource(self.observation_id,kind='account_pool',provider=self.provider,
            capacity=sum(x.concurrency for x in self.limits),
            accounts=[dict(account_alias=x.account_id,capacity=x.concurrency,
                requests_per_second=x.requests_per_second,tokens_per_second=x.tokens_per_second)
                for x in self.limits])

    @contextmanager
    def lease(self, *, estimated_tokens=0, timeout=60, excluded=()):
        self.register()
        if type(estimated_tokens) is not int or estimated_tokens < 0 or timeout <= 0:
            raise ValueError('invalid_lease_request')
        eligible = [x for x in self.limits if x.account_id not in excluded]
        if not eligible:
            raise ValueError('all_accounts_excluded')
        if all(x.tokens_per_second is not None and estimated_tokens > x.tokens_per_second
               for x in eligible):
            raise ValueError('packet_exceeds_all_account_budgets')
        ticket = object()
        deadline = time.monotonic() + timeout
        selected = None
        request_id=uuid4().hex
        emit(request_id,'account','waiting',pool_id=self.observation_id)
        with self.condition:
            self.waiters.append(ticket)
            try:
                while selected is None:
                    now = time.monotonic()
                    if now >= deadline:
                        raise TimeoutError('account_capacity_wait_timeout')
                    delay = deadline - now
                    for window in self.windows:
                        while window and now - window[0][0] >= 1:
                            window.popleft()
                        if window:
                            delay = min(delay, max(.001, window[0][0] + 1 - now))
                    if self.waiters[0] is ticket:
                        for offset in range(len(self.limits)):
                            i = (self.cursor + offset) % len(self.limits)
                            limit, window = self.limits[i], self.windows[i]
                            if limit.account_id in excluded:
                                continue
                            if self.active[i] >= limit.concurrency:
                                continue
                            if limit.requests_per_second is not None and len(window) >= limit.requests_per_second:
                                continue
                            if limit.tokens_per_second is not None and sum(x[1] for x in window) + estimated_tokens > limit.tokens_per_second:
                                continue
                            selected = i
                            self.active[i] += 1
                            request_slot=next(s for s in range(1,limit.concurrency+1) if s not in self.occupied[i])
                            self.occupied[i].add(request_slot)
                            if limit.requests_per_second is not None or limit.tokens_per_second is not None:
                                window.append((now, estimated_tokens))
                            self.cursor = (i + 1) % len(self.limits)
                            break
                    if selected is None:
                        self.condition.wait(delay)
            finally:
                self.waiters.remove(ticket)
                self.condition.notify_all()
                if selected is None:
                    emit(request_id,'account','failed',pool_id=self.observation_id)
        try:
            resource_token=resource.set({**resource.get(),**dict(pool_id=self.observation_id,account_alias=self.limits[selected].account_id,request_slot=request_slot,lease_id=request_id)})
            emit(request_id,'account','running',pool_id=self.observation_id,
                 account_alias=self.limits[selected].account_id,request_slot=request_slot)
            yield self.limits[selected].account_id
        finally:
            with self.condition:
                self.active[selected] -= 1
                self.occupied[selected].remove(request_slot)
                self.condition.notify_all()
            emit(request_id,'account','released',pool_id=self.observation_id,
                 account_alias=self.limits[selected].account_id,request_slot=request_slot)
            resource.reset(resource_token)

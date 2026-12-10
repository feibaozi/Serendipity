from concurrent.futures import ThreadPoolExecutor
import threading
import pytest
from app.news_policy.account_pool import AccountLimit, AccountPool


def test_independent_capacity_and_release():
    pool = AccountPool([AccountLimit('a', 1), AccountLimit('b', 1)])
    with pool.lease() as a:
        with pool.lease() as b:
            assert a != b
            with pytest.raises(TimeoutError):
                with pool.lease(timeout=.01):
                    pytest.fail('overallocated')
    assert pool.active == [0, 0]
    assert not pool.waiters


def test_error_releases_slot():
    pool = AccountPool([AccountLimit('a', 1)])
    with pytest.raises(RuntimeError):
        with pool.lease():
            raise RuntimeError()
    with pool.lease(timeout=.1) as account:
        assert account == 'a'


def test_token_budget_uses_other_account_and_does_not_refund_dispatch():
    pool = AccountPool([AccountLimit('a', 2, 4, 100), AccountLimit('b', 2, 4, 100)])
    with pool.lease(estimated_tokens=80) as a:
        pass
    with pool.lease(estimated_tokens=80) as b:
        assert a != b
    with pytest.raises(TimeoutError):
        with pool.lease(estimated_tokens=30, timeout=.01):
            pytest.fail('token limit exceeded')
    with pytest.raises(ValueError):
        with pool.lease(estimated_tokens=101):
            pass


def test_distinct_workers_can_work_together():
    pool = AccountPool([AccountLimit('a', 1), AccountLimit('b', 1)])
    barrier = threading.Barrier(2)
    def work():
        with pool.lease(timeout=1) as account:
            barrier.wait(timeout=1)
            return account
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(work) for _ in range(2)]
        assert {f.result() for f in futures} == {'a', 'b'}


def test_no_duplicate_account_capacity():
    with pytest.raises(ValueError):
        AccountPool([AccountLimit('a', 1), AccountLimit('a', 1)])


def test_rate_window_expires_with_an_active_slot():
    pool = AccountPool([AccountLimit('a', 2, 1, 100)])
    with pool.lease(estimated_tokens=100):
        with pool.lease(estimated_tokens=100, timeout=2):
            assert pool.active == [2]


@pytest.mark.parametrize('value', [0, -1, True, 1.5])
def test_invalid_limit_rejected(value):
    with pytest.raises(ValueError):
        AccountLimit('a', value)


def test_rps_independent_of_free_concurrency():
    pool = AccountPool([AccountLimit('a', 16, 1)])
    with pool.lease():
        pass
    with pytest.raises(TimeoutError):
        with pool.lease(timeout=.01):
            pass

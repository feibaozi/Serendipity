"""Error classification cannot reveal another project's approval/run."""
from test_research_lab_live_result import published,env


def test_unknown_and_foreign_run_remain_not_found(published):
    e=published
    base=f'/projects/{e.project}/runs/'
    assert e.client.get(base+'f'*32+'/result').status_code==404
    other=e.f.create('Separate fixed engineering project.')
    assert e.client.get(f'/projects/{other}/runs/{e.aid}/result').status_code==404

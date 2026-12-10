"""Fixture only: a pre-publication audit receipt versus a verified description result."""
import json

import pytest
from pydantic import ValidationError

from app.api.research_team_inbox import Supplement
from app.research_lab import execution, result_team_review as review
from app.research_lab.planning import canonical, seal
from test_research_lab_data_registration import e, spec
from test_result_team_review import saved


METRIC = 'description.effective_stock_days'


@pytest.fixture
def archive(e, request):
    # This fixed independent audit is a test premise, not a production source.
    # Create it before installing the synthetic publication, never from its footer.
    assert not (e.ws.root / 'runs' / ('3' * 32)).exists()
    case = getattr(request, 'param', 'different')
    contract = dict(execution.DESCRIPTION_FIXED, symbols=['000001', '000002'],
                    calendar=spec()['calendar'], availability='unknown')
    if case == 'scope':
        contract['calendar'] = contract['calendar'][:-1]
    audit = dict(project='1'*32, snapshot=execution.digest(e.path), spec=seal(contract),
                 metric='candidate_stock_days' if case == 'candidate' else METRIC,
                 count=2 if case == 'equal' else 3)
    receipt = canonical(audit)
    work = dict(role='data', observed=f"{audit['metric']}={audit['count']}",
                source='published/result.json' if case == 'copy' else seal(receipt))
    if case == 'unbound':
        work['observed'] = 'description.effective_stock_days=9'
    if case == 'missing':
        return None
    return canonical(work), receipt


def _compare(saved, archive):
    """Only fixture-owned receipts enter here; neither a question nor an API payload is input."""
    if archive is None:
        return None
    original, receipt = archive
    work, audit = json.loads(original), json.loads(receipt)
    if (work['role'] != 'data' or work['source'] != seal(receipt) or audit['metric'] != METRIC
            or type(audit['count']) is not int or audit['count'] < 0
            or work['observed'] != f"{METRIC}={audit['count']}"):
        return None
    root, project, approval = saved.args
    identity, packet, status = review._load(root, project, approval, dict(project_id=project, approval_id=approval))
    if status != 'succeeded' or packet['dataset']['method'] != review.DESCRIPTION:
        return None
    with saved.ws.connection(readonly=True) as db:
        _, plan = review.bound_run(db, root, project, approval)
    footer = packet['facts']['sample_footer']
    if (plan['plan_hash'] != identity['plan_hash'] or seal(plan['execution_spec']) != audit['spec']
            or audit['project'] != project or packet['provenance']['snapshot_sha256'] != audit['snapshot']
            or footer['artifact'] != 'observations.parquet' or footer['rows'] == audit['count']):
        return None
    return dict(metric=METRIC, work=seal(original), quote=work['observed'], audit=work['source'],
                identity=identity, result_ref=packet['result_ref'], observation=footer)


@pytest.mark.parametrize('saved', ['description_ok'], indirect=True)
@pytest.mark.parametrize('archive', ['different','candidate','scope','equal','copy','missing','unbound'], indirect=True)
def test_frozen_count_pair(archive, saved, request):
    pair = _compare(saved, archive)
    if request.node.callspec.params['archive'] != 'different':
        assert pair is None
        return
    assert pair['work'] == seal(archive[0]) and pair['audit'] == seal(archive[1])
    assert pair['quote'] == METRIC + '=3'
    assert pair['identity']['attempt_id'] == saved.attempt
    assert pair['observation'] == dict(rows=2, artifact='observations.parquet',
        sha256=saved.run['run_receipt']['artifacts']['observations.parquet'])


@pytest.mark.parametrize('saved', ['description_bad_rows'], indirect=True)
def test_inconsistent_publication_is_not_a_challenge(archive, saved):
    with pytest.raises(ValueError, match='footer and structured count disagree'):
        _compare(saved, archive)


@pytest.mark.parametrize('extra', [dict(count=3), dict(index={})])
def test_registered_material_does_not_accept_caller_evidence(extra):
    body = dict.fromkeys(('expected_version','expected_decision','expected_summary'), '0'*64)
    with pytest.raises(ValidationError) as error:
        Supplement.model_validate(dict(body, branch='data', allow_local_review=True,
            material=dict(ref='dataset', preview_hash='1'*64, **extra)))
    assert any(e['type'] == 'extra_forbidden' and e['loc'][-1] in extra for e in error.value.errors())

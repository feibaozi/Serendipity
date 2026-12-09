"""Owners receive public library scope and actual standing-purpose status."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import library_qualification as library
from app.research_lab import team_owner_work as owner, team_summary_work as adapter
from team_primary_fixture import prepare_lead
from test_team_summary_owner_work import paid
from test_library_metadata import metadata

pytestmark = pytest.mark.usefixtures('metadata')


def install(root):
    return library.admit(root, authority_ref='fixture:standing-library-research')


def opened(db):
    lead = prepare_lead(db, 'p', question='核查合成目录范围。', materials={'catalog': '已审合成目录。'})
    return lead['owner_work_id'], lead, lead['packet']


def progress():
    return dict(task_progress=dict(summary='Checked the current evidence.', evidence_refs=['catalog'],
        unresolved='The next decision needs review.', next_action='continue', wait_for=None))


def test_purpose_check_reads_root_identity_without_enumerating_candidates(tmp_path, metadata, monkeypatch):
    from app.research_lab import library_metadata
    policy_ref = install(tmp_path)
    monkeypatch.setattr(library_metadata, '_build_catalogue', lambda *a, **kw: pytest.fail('full catalogue scan'))
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db:
        assert adapter.platform_capabilities(db)['library_research']['policy_ref'] == policy_ref
        path = metadata / '.qdc' / 'marker.json'
        marker = json.loads(path.read_text(encoding='utf-8'))
        marker['root_id'] = 'different-root'
        path.write_text(json.dumps(marker), encoding='utf-8')
        assert adapter.platform_capabilities(db)['library_research']['purpose_status'] == 'unavailable'


def test_owner_new_wire_explains_full_library_and_actual_installed_purpose(tmp_path):
    policy_ref = install(tmp_path)
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, packet = opened(db)
        context = packet['platform_capabilities']['library_research']
        assert context['purpose_status'] == 'installed' and context['policy_ref'] == policy_ref
        assert context['metadata_scope'] == 'full_library_candidates'
        assert context['registered_catalogue_scope'] == 'registered_snapshots_only'
        assert context['formal_execution_authorized'] is False
        from app.api.research_role_transport import _Provider
        wire = json.dumps(_Provider._messages(packet), ensure_ascii=False)
        for phrase in ['library_metadata', 'library_qualify', 'library_register', '无需逐源', '不代表全库',
                       'research_allowed', 'external_allowed', '具体计划', '已安装']:
            assert phrase in wire
        assert str(tmp_path) not in wire


def test_missing_purpose_is_explicit_and_later_install_never_rewrites_claim(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        work, _, packet = opened(db)
        frozen = deepcopy(packet)
        assert packet['platform_capabilities']['library_research']['purpose_status'] == 'unavailable'
        assert '未安装或当前不可用' in packet['instruction']
        install(tmp_path)
        assert owner.prepare(db, 'p', work) == frozen
        result = owner.receive(db, 'p', work, step_binding=packet['binding'], raw=progress(), producer=paid(packet))
        assert result['state'] == 'ready'
        following = owner.prepare(db, 'p', work)
        assert following['platform_capabilities']['library_research']['purpose_status'] == 'installed'
        assert owner.require_step(db, 'p', frozen, current=False) == frozen


@pytest.mark.parametrize('field,value', [('owner', 'foreign-owner'), ('purpose', 'other-purpose'),
                                       ('namespace', 'foreign.namespace'), ('authority_ref', '')])
def test_invalid_purpose_cannot_be_advertised_as_installed(tmp_path, field, value):
    install(tmp_path)
    path = tmp_path / 'library_qualification/policy.json'
    policy = json.loads(path.read_text(encoding='utf-8'))
    policy[field] = value
    path.write_text(json.dumps(policy), encoding='utf-8')
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db:
        context = adapter.platform_capabilities(db)['library_research']
        assert context['purpose_status'] == 'unavailable' and context['policy_ref'] is None


def test_old_operation_manifest_claim_remains_exact_after_context_is_added(tmp_path, monkeypatch):
    actual = adapter.platform_capabilities
    guidance = adapter.platform_tool_guidance
    def old_manifest(db=None, materials=None):
        result = actual(db, materials)
        result.pop('library_research')
        return result
    monkeypatch.setattr(adapter, 'platform_capabilities', old_manifest)
    monkeypatch.setattr(adapter, 'platform_tool_guidance', lambda manifest: '')
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        work, _, packet = opened(db)
        frozen = deepcopy(packet)
        monkeypatch.setattr(adapter, 'platform_capabilities', actual)
        monkeypatch.setattr(adapter, 'platform_tool_guidance', guidance)
        install(tmp_path)
        assert owner.prepare(db, 'p', work) == frozen
        assert owner.require_step(db, 'p', frozen, current=False) == frozen

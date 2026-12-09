import json

import pytest


def test_company_materials_use_returned_code_and_preserve_source(monkeypatch):
    from app.object_graph import company_materials as source
    calls = []

    def fetch(symbol):
        calls.append(symbol)
        return {'A股代码': '688256', 'A股简称': '寒武纪', '主营业务': '人工智能核心芯片研发设计及销售。',
                '经营范围': '软件技术服务。', '机构简介': '这是不需要送入画像的工商沿革。'}

    chain = {'stock_profiles': [{'symbol': '688256.SH', 'profile_materials': ['资料缺口：未提供资料。']}]}
    monkeypatch.setattr(source, '_fetch', fetch)
    enriched = source.supplement_missing_company_materials(chain)
    assert calls == ['688256.SH']
    assert '主营业务' in enriched['stock_profiles'][0]['profile_materials'][0]
    assert '人工智能核心芯片研发设计及销售。' in enriched['stock_profiles'][0]['profile_materials'][0]
    assert 'https://webapi.cninfo.com.cn/api/sysapi/p_sysapi1133' in json.dumps(enriched)
    assert '工商沿革' not in json.dumps(enriched)
    assert chain['stock_profiles'][0]['profile_materials'][0].startswith('资料缺口')
    assert source.supplement_missing_company_materials(enriched) == enriched
    assert len(calls) == 1


def test_company_source_does_not_relabel_another_security(monkeypatch):
    from app.object_graph import company_materials as source
    monkeypatch.setattr(source, '_fetch', lambda _: {'A股代码': '600000', '主营业务': '银行业务。'})
    chain = {'stock_profiles': [{'symbol': '688256.SH', 'profile_materials': ['资料缺口：没有资料。']}]}
    with pytest.raises(ValueError, match='company_material_symbol_mismatch'):
        source.supplement_missing_company_materials(chain)


def test_company_worker_is_bounded_and_never_exposes_private_error(monkeypatch):
    from app.object_graph import company_materials as source
    import subprocess
    def timed_out(*args, **kwargs):
        assert kwargs['timeout'] == 45
        assert kwargs['capture_output'] is True
        raise subprocess.TimeoutExpired('private process details', 45)
    monkeypatch.setattr(source.subprocess, 'run', timed_out)
    with pytest.raises(ValueError) as failure:
        source._fetch('688256.SH')
    assert str(failure.value) == 'company_material_source_unavailable'

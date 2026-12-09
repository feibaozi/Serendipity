"""Supplement explicit company-material gaps from a bounded public CNInfo read."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import re
import subprocess
import sys

from app.object_graph.creation import has_business_materials


SOURCE_URL = 'https://webapi.cninfo.com.cn/api/sysapi/p_sysapi1133'


def _fetch(symbol):
    if not re.fullmatch(r'\d{6}\.(SH|SZ|BJ)', symbol):
        raise ValueError('company_material_symbol_invalid')
    # The installed library has no timeout parameter here. Bound its whole worker,
    # without monkeypatching requests or leaving a stuck thread in the backend.
    code = ('import akshare as ak,sys; '
            'print(ak.stock_profile_cninfo(symbol=sys.argv[1]).to_json(orient="records",force_ascii=False))')
    try:
        result = subprocess.run([sys.executable, '-X', 'utf8', '-B', '-c', code, symbol[:6]],
            capture_output=True, text=True, encoding='utf-8', timeout=45,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        records = json.loads(result.stdout) if result.returncode == 0 else []
    except (subprocess.SubprocessError, OSError, ValueError):
        raise ValueError('company_material_source_unavailable') from None
    if len(records) != 1 or not isinstance(records[0], dict):
        raise ValueError('company_material_source_empty_or_ambiguous')
    return records[0]


def supplement_missing_company_materials(chain):
    result = deepcopy(chain)
    for profile in result.get('stock_profiles', []):
        if not isinstance(profile, dict) or has_business_materials(profile.get('profile_materials') or []):
            continue
        symbol = profile.get('symbol')
        if not isinstance(symbol, str) or not re.fullmatch(r'\d{6}\.(SH|SZ|BJ)', symbol):
            raise ValueError('company_material_symbol_invalid')
        record = _fetch(symbol)
        if str(record.get('A股代码') or '') != symbol[:6]:
            raise ValueError('company_material_symbol_mismatch')
        stamp = datetime.now(timezone.utc).isoformat()
        materials = []
        for field in ('主营业务', '经营范围'):
            text = record.get(field)
            if isinstance(text, str) and text.strip() and has_business_materials([text]):
                materials.append(f'公司业务资料原文；证券={symbol}；来源={SOURCE_URL}?scode={symbol[:6]}；'
                                 f'采集时间={stamp}；字段={field}：{text.strip()}')
        if not materials:
            raise ValueError('company_business_materials_missing')
        profile['profile_materials'] = materials
    return result

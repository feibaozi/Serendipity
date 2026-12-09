"""Explicit market-driver roles sharing canonical object identity."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
import yaml

from app.object_graph.identity import identity_fingerprint
from app.object_graph.models import Key, ObjectDraft, StrictModel, Text
from app.object_graph.repository import create_object_in_transaction

Category = Literal['industrial', 'energy', 'pricing', 'authority', 'macro_data', 'risk_asset']
Market = Literal['CN_A', 'US_EQUITY', 'GLOBAL_EQUITY']
CATALOG_PATH = Path(__file__).resolve().parents[4] / 'config/market_drivers.yaml'
GROUP_FOCUS = {
    'industrial': '区分供给、需求、库存与加工利润；生产端和使用端可能出现不同后果。',
    'energy': '区分供给中断、需求变化及地缘预期；成本与通胀解释不能代替已实现影响。',
    'pricing': '严格核对地区、期限、报价方向及有效/目标利率；定价、信用和跨境配置分别解释。',
    'authority': '区分正式操作、政策指引、个人表态与转述；不能由提及机构推出已实施政策。',
    'macro_data': '核对指标、周期和单位；只有提供预期基准才能谈超预期，不把相关指标混成同一序列。',
    'risk_asset': '区分资产变化、来源解释及可能跨市场联系；不由同步涨跌证明资金流或永久避险。',
}


class Mechanism(StrictModel):
    statement: Text
    conditions: list[Text] = Field(min_length=1)


class Driver(StrictModel):
    key: Key
    category: Category
    object: ObjectDraft
    triggers: list[Text] = Field(min_length=1)
    mechanisms: list[Mechanism] = Field(min_length=1)
    boundaries: list[Text] = Field(min_length=1)
    markets: list[Market] = Field(min_length=1)

    @model_validator(mode='after')
    def unique_markets(self):
        if len(set(self.markets)) != len(self.markets):
            raise ValueError('duplicate_driver_market')
        return self


class DriverCatalog(StrictModel):
    version: Literal['market_driver_catalog_v1']
    reviewed_on: date
    drivers: list[Driver] = Field(min_length=1)

    @model_validator(mode='after')
    def unique_identity(self):
        if len({d.key for d in self.drivers}) != len(self.drivers):
            raise ValueError('duplicate_driver_key')
        if len({identity_fingerprint(d.object) for d in self.drivers}) != len(self.drivers):
            raise ValueError('duplicate_driver_identity')
        return self


def load_catalog(path: Path = CATALOG_PATH) -> DriverCatalog:
    return DriverCatalog.model_validate(yaml.safe_load(path.read_text(encoding='utf-8')))


def register_catalog(conn, catalog: DriverCatalog) -> dict[str, str]:
    """Caller owns the transaction and explicitly chooses the database."""
    return {driver.key: create_object_in_transaction(conn, driver.object)['object']['object_id']
            for driver in catalog.drivers}


def load_required_driver_ids(conn) -> list[str]:
    ids = []
    for driver in load_catalog().drivers:
        row = conn.execute('SELECT object_id FROM standard_object_v2 WHERE identity_hash=?',
                           (identity_fingerprint(driver.object),)).fetchone()
        if row is None:
            raise ValueError('driver_catalog_not_registered: ' + driver.key)
        ids.append(row['object_id'])
    return ids

"""Read one board publication for discovery readiness and brief observations."""
import json
from pathlib import Path
import sqlite3

from .board_import import read_board_day


class PublishedBoardReader:
    def __init__(self, path, publication_id, *, stock_rows_reader):
        self.path = Path(path).resolve()
        self.publication_id = publication_id
        self.stock_rows_reader = stock_rows_reader
        with sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True) as conn:
            row = conn.execute('SELECT manifest FROM board_publication WHERE id=?',
                               (publication_id,)).fetchone()
        if row is None:
            raise ValueError('Unknown board publication')
        self.manifest = json.loads(row[0])

    def observations(self, trade_date, *, board_code=None, include_members=False):
        if not self.manifest['start'] <= trade_date <= self.manifest['end']:
            raise ValueError('Observation outside published board dates')
        codes = [code for code in self.manifest['boards']
                 if board_code is None or code == board_code]
        boards = [read_board_day(self.path, self.publication_id, code, trade_date)
                  for code in codes]
        members = sorted({member for board in boards for member in board['members']})
        rows = self.stock_rows_reader(members, trade_date) if self.stock_rows_reader else None
        stock_rows = {}
        for row in rows or []:
            if row['trade_day'] != trade_date or row['symbol'] not in members:
                continue
            key = row['symbol']
            if key in stock_rows and stock_rows[key] != row:
                raise ValueError(f'Conflicting member daily key: {key}')
            stock_rows[key] = row
        result = []
        for board in boards:
            directory = board['directory'] or {}
            price = board['price'] or {}
            member_observations = None
            if include_members:
                member_observations = []
                for member in board['members']:
                    row = stock_rows.get(member)
                    member_observations.append({
                        'symbol': member,
                        'trade_date': trade_date,
                        'status': ('not_checked' if rows is None else
                                   'observed' if row else 'unmatched'),
                        'missing_fields': (
                            ['daily_record'] if rows is not None and row is None else
                            [field for field in ('open', 'high', 'low', 'close', 'volume', 'amount')
                             if row is not None and row.get(field) is None]
                        ),
                        'daily': ({field: row.get(field) for field in
                                   ('open', 'high', 'low', 'close', 'volume', 'amount')}
                                  if row else None),
                    })
            matched = sum(member in stock_rows for member in board['members']) if rows is not None else None
            unmatched = len(board['members']) - matched if matched is not None else None
            result.append(dict(
                system=board['system'], board_code=board['board'],
                name=directory.get('name'), classification=directory.get('classification'),
                trade_date=trade_date, publication_id=self.publication_id,
                close=price.get('close'), pct_change=price.get('price_pct'),
                directory_pct_change=directory.get('directory_pct'),
                member_status=board['member_status'],
                observed_member_count=len(board['members']), matched_member_count=matched,
                unmatched_member_count=unmatched,
                expected_member_count=None, member_ranking_ready=False,
                price_readable=price.get('close') is not None,
                limitations=board['limitations'],
                **({'member_observations': member_observations} if include_members else {}),
            ))
        return result

    def __call__(self, trade_date, *, sector_type='all', sector_code=None,
                 sector_source_id=None):
        if sector_source_id and sector_source_id != self.manifest['system']:
            raise ValueError('Requested classification differs from published board system')
        classifications = {'industry': '行业板块', 'concept': '概念板块'}
        observations = self.observations(
            trade_date, board_code=sector_code, include_members=bool(sector_code))
        if sector_type != 'all':
            if sector_type not in classifications:
                raise ValueError('Unsupported board classification filter')
            observations = [row for row in observations
                            if row['classification'] == classifications[sector_type]]
        if sector_code:
            observations = [row for row in observations if row['board_code'] == sector_code]
        sectors = []
        for row in observations:
            member_status = 'partial' if row['observed_member_count'] else 'unknown'
            stock_status = (
                'unavailable' if row['matched_member_count'] is None else
                'partial' if row['unmatched_member_count'] or row['expected_member_count'] is None else
                'passed'
            )
            sectors.append(dict(
                sector_type=row['classification'], sector_code=row['board_code'],
                sector_name=row['name'], system=row['system'],
                member_count=row['observed_member_count'], active_member_count=None,
                membership_status=member_status,
                sector_daily=dict(status='passed' if row['price_readable'] else 'blocked',
                                  source_id=row['system'], publication_id=self.publication_id),
                stock_daily=dict(status=stock_status,
                                 observed_count=row['matched_member_count'],
                                 unmatched_count=row['unmatched_member_count'],
                                 expected_count=row['observed_member_count']),
                observation=row,
            ))
        board_price_readable = any(row['price_readable'] for row in observations)
        blockers = [] if board_price_readable else ['board_daily_missing']
        warnings = ['historical_member_completeness_unknown']
        if any(row['unmatched_member_count'] for row in observations):
            warnings.append('some_observed_members_have_no_exact_daily_match')
        core_status = 'partial' if board_price_readable else 'blocked'
        return dict(
            contract_version='published_board_readiness_v1', trade_date=trade_date,
            sector_scope=dict(sector_type=sector_type, sector_code=sector_code,
                              sector_count=len(sectors), sector_source_id=self.manifest['system']),
            status=core_status, core_status=core_status, read_only=True, writes_performed=False,
            future_data_used=None, time_mode='current_revision_for_retrospective_use',
            can_compute_base_anomaly=False, can_compute_capital_score=False,
            capital_data_mode='missing', blocking_reasons=blockers,
            warnings=warnings,
            layers=dict(point_in_time_membership=dict(status='partial', expected_sector_count=None),
                        sector_daily=dict(status='passed' if board_price_readable else 'blocked'),
                        stock_daily=dict(status='partial' if any(row['matched_member_count'] is not None for row in observations)
                                          else 'unavailable', expected_member_count=None)),
            sectors=sectors,
        )


class QdcMarketBoardReader:
    """Unified read-only Eastmoney board reader backed directly by qdc_market.sqlite.

    Preserves the exact PublishedBoardReader contract (observations + __call__)
    so market discovery readiness and daily research briefs seamlessly read all
    1,094 Eastmoney boards, observed members, daily bars, and mainflow while
    strictly enforcing ADR-02 (expected_member_count=None, member_ranking_ready=False).
    """

    LIMITATIONS = [
        "Member rows are observed coverage from QDC dc_member; historical full denominator is unknown (ADR-02).",
        "Board prices are current-revision retrospective observations from qdc_market.sqlite.",
    ]

    def __init__(self, store_path: str | Path, *, system: str = "eastmoney"):
        from app.platform_data.query_facade import get_board_date_range, get_watermarks

        self.path = Path(store_path).resolve()
        self.system = system
        watermarks = get_watermarks(store_path=self.path)
        board_wm = (watermarks.get("domains") or {}).get("board_industry") or {}
        if board_wm.get("status") != "ready" or board_wm.get("publication_id") is None:
            raise ValueError("qdc_market_board_domain_empty")
        self.publication_id = int(board_wm["publication_id"])
        self.platform_updated_at = board_wm.get("platform_updated_at")
        start_day, end_day = get_board_date_range(system=system, store_path=self.path)
        if not start_day or not end_day:
            raise ValueError("qdc_market_board_daily_empty")
        self.manifest = {
            "system": system,
            "start": start_day,
            "end": end_day,
            "publication_id": self.publication_id,
            "platform_updated_at": self.platform_updated_at,
            "limitations": list(self.LIMITATIONS),
        }

    def observations(self, trade_date: str, *, board_code: str | None = None, include_members: bool = False):
        from app.platform_data.query_facade import (
            get_board_member_observations,
            get_board_observations,
        )

        if not (self.manifest["start"] <= trade_date <= self.manifest["end"]):
            raise ValueError(
                f"Observation outside published board dates ({self.manifest['start']}..{self.manifest['end']})"
            )

        if include_members and board_code:
            detail = get_board_member_observations(
                trade_date, board_code, system=self.system, store_path=self.path
            )
            boards = [detail] if detail is not None else []
        else:
            boards = get_board_observations(
                trade_date,
                system=self.system,
                board_code=board_code,
                include_members=include_members,
                store_path=self.path,
            )

        result = []
        for board in boards:
            obs_count = int(board.get("observed_member_count") or 0)
            entry = dict(
                system=board["system"],
                board_code=board["board_code"],
                name=board.get("name"),
                classification=board.get("classification"),
                trade_date=trade_date,
                publication_id=self.publication_id,
                platform_updated_at=self.platform_updated_at,
                open=board.get("open"),
                high=board.get("high"),
                low=board.get("low"),
                close=board.get("close"),
                volume=board.get("volume"),
                amount=board.get("amount"),
                pct_change=board.get("price_pct"),
                directory_pct_change=board.get("directory_pct"),
                member_status=board.get("member_status") or ("observed_incomplete" if obs_count else "unknown"),
                observed_member_count=obs_count,
                matched_member_count=board.get("matched_member_count"),
                unmatched_member_count=board.get("unmatched_member_count"),
                mainflow_observed_count=board.get("mainflow_observed_count"),
                mainflow_net_amount_sum=board.get("mainflow_net_amount_sum"),
                expected_member_count=None,
                member_ranking_ready=False,
                price_readable=board.get("close") is not None,
                limitations=list(self.LIMITATIONS),
            )
            if include_members:
                entry["member_observations"] = board.get("member_observations") or []
            result.append(entry)

        result.sort(
            key=lambda row: (
                row["pct_change"] is None,
                -(float(row["pct_change"]) if row["pct_change"] is not None else 0.0),
                row["board_code"],
            )
        )
        return result

    def __call__(self, trade_date: str, *, sector_type: str = "all", sector_code: str | None = None, sector_source_id: str | None = None):
        if sector_source_id and sector_source_id != self.system:
            raise ValueError("Requested classification differs from published board system")
        classifications = {"industry": "行业板块", "concept": "概念板块"}
        observations = self.observations(
            trade_date,
            board_code=sector_code,
            include_members=bool(sector_code),
        )
        if sector_type != "all":
            if sector_type not in classifications:
                raise ValueError("Unsupported board classification filter")
            observations = [row for row in observations if row["classification"] == classifications[sector_type]]
        if sector_code:
            code_upper = sector_code.strip().upper()
            observations = [row for row in observations if row["board_code"].upper() == code_upper]

        sectors = []
        for row in observations:
            member_status = "partial" if row["observed_member_count"] else "unknown"
            stock_status = (
                "unavailable"
                if row["matched_member_count"] is None
                else "partial"
                if row["unmatched_member_count"] or row["expected_member_count"] is None
                else "passed"
            )
            sectors.append(
                dict(
                    sector_type=row["classification"],
                    sector_code=row["board_code"],
                    sector_name=row["name"],
                    system=row["system"],
                    member_count=row["observed_member_count"],
                    active_member_count=None,
                    membership_status=member_status,
                    sector_daily=dict(
                        status="passed" if row["price_readable"] else "blocked",
                        source_id=row["system"],
                        publication_id=self.publication_id,
                    ),
                    stock_daily=dict(
                        status=stock_status,
                        observed_count=row["matched_member_count"],
                        unmatched_count=row["unmatched_member_count"],
                        expected_count=row["observed_member_count"],
                    ),
                    observation=row,
                )
            )
        board_price_readable = any(row["price_readable"] for row in observations)
        blockers = [] if board_price_readable else ["board_daily_missing"]
        warnings = ["historical_member_completeness_unknown"]
        if any(row["unmatched_member_count"] for row in observations):
            warnings.append("some_observed_members_have_no_exact_daily_match")
        core_status = "partial" if board_price_readable else "blocked"
        return dict(
            contract_version="published_board_readiness_v2_qdc",
            trade_date=trade_date,
            platform_updated_at=self.platform_updated_at,
            published_date_range={"start": self.manifest["start"], "end": self.manifest["end"]},
            sector_scope=dict(
                sector_type=sector_type,
                sector_code=sector_code,
                sector_count=len(sectors),
                sector_source_id=self.system,
            ),
            status=core_status,
            core_status=core_status,
            read_only=True,
            writes_performed=False,
            future_data_used=None,
            time_mode="current_revision_for_retrospective_use",
            can_compute_base_anomaly=board_price_readable,
            can_compute_capital_score=board_price_readable,
            capital_data_mode="direct_observed_members" if board_price_readable else "missing",
            blocking_reasons=blockers,
            warnings=warnings,
            layers=dict(
                point_in_time_membership=dict(status="partial", expected_sector_count=None),
                sector_daily=dict(status="passed" if board_price_readable else "blocked"),
                stock_daily=dict(
                    status="partial" if board_price_readable else "unavailable",
                    expected_member_count=None,
                ),
                capital_flow=dict(
                    status="partial" if board_price_readable else "unavailable",
                    data_mode="direct_observed_members" if board_price_readable else "missing",
                ),
            ),
            sectors=sectors,
        )

"""Isolated receipt projections; no market rows, clock, database or transport."""
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from app.research_lab.followup import decision_card


DOCS = Path(__file__).resolve().parents[2] / 'docs'


def requirement(scope, minimum, trigger):
    return dict(scope=scope, minimum=minimum, trigger=trigger)


def fact(scope, count, receipt):
    return dict(scope=scope, count=count, receipt=receipt)


def evaluate(rules, facts, version='v1'):
    card = dict(question_version=dict(state='confirmed', version_key='v1'), attempt_id='run',
                input_hash='current', actions=[], authorized_to_execute=False, automatic_next_round=False)
    refs = {'material_requirements':'frozen-design', 'material_inventory':'receipt-list'}
    rows = {k:dict(project='topic', version=version, ref=ref, value=v)
            for (k, ref), v in zip(refs.items(), (rules, facts), strict=True)}
    packet = dict(binding=dict(project='topic', approval='plan', attempt='run', version='v1',
                  input_hash='current'), required_units=tuple(rules), references=refs, records=rows)
    original = deepcopy(packet)
    with patch.object(decision_card, 'read_card', return_value=card):
        projected = decision_card.read_evidence_card(None, 'topic', 'plan', packet)
    assert original == packet and projected['evidence_handoff_option'] is None
    assert not projected['automatic_next_round'] and not projected['evidence_assessment']['authorized_to_execute']
    return projected['evidence_assessment']


class MaterialReview(unittest.TestCase):
    def test_calendar_endpoint_is_not_delivery(self):
        source = (DOCS / '2026-11-21-short-term-reversal-case.md').read_text(encoding='utf8')
        self.assertIn('本地日线只到 11-19', source)
        self.assertIn('2026-12-29', source)
        scope = '沪深冻结窗口/至2026-12-29'
        keys = ('交易日历','日线','复权','身份','ST','停复牌')
        rules = {k:requirement(scope, 1, '收到覆盖末个标签端点的'+k+'材料后核对') for k in keys}
        facts = {'交易日历':fact(scope, 1, 'A/日历端点'), '日线':fact(scope, 0, 'A/11-22到货盘点')}
        out = evaluate(rules, facts)
        self.assertEqual(out['action'], 'wait_for_material')
        self.assertEqual(out['reason']['日线']['status'], 'insufficient')
        self.assertIsNone(out['reason']['复权']['observed'])
        # Even on the specified date, an unchanged inventory carries no new evidence.
        facts['交易日历']['receipt'] = '合成/当日已到12-29'
        self.assertEqual(evaluate(rules, facts)['action'], 'wait_for_material')
        ready = {k:fact(scope, 1, '合成到齐/'+k) for k in keys}
        self.assertEqual(evaluate(rules, ready)['action'], 'review_admission')
        self.assertEqual(evaluate(rules, ready, version='old')['action'], 'review_inputs')

    def test_contract_switch_cannot_supply_a_baseline(self):
        source = (DOCS / '2026-11-21-research-cases-bcdf.md').read_text(encoding='utf8')
        self.assertIn('PX2701` 11-02 至 11-19 有 14 个', source)
        self.assertIn('同一时段此前 20 个有效配对日', source)
        keys = ('夜盘有效配对日','白盘有效配对日')
        rules = {k:requirement('PX2701/'+k, 20, '核实同约同窗完整分钟与日线') for k in keys}
        facts = {k:fact(rules[k]['scope'], 14, 'D/11-19配对盘点') for k in keys}
        self.assertEqual(evaluate(rules, facts)['action'], 'wait_for_material')
        ready = {k:fact(rules[k]['scope'], 20, '合成同约到齐/'+k) for k in keys}
        self.assertEqual(evaluate(rules, ready)['action'], 'review_admission')
        switched = {k:requirement('新合约/'+k, 20, rules[k]['trigger']) for k in keys}
        out = evaluate(switched, ready)
        self.assertEqual(out['action'], 'wait_for_material')
        self.assertTrue(all(c['status']=='scope_mismatch' and c['observed'] is None
                            for c in out['reason'].values()))

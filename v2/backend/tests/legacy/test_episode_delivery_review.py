import unittest
from pathlib import Path
from unittest.mock import patch

from app.research_lab.followup import decision_card


SOURCE = Path(__file__).resolve().parents[2] / 'docs/2026-11-21-research-cases-bcdf.md'


def assess(**values):
    card = dict(question_version={'state':'confirmed','version_key':'v'}, attempt_id='attempt',
                input_hash='input', actions=[], automatic_next_round=False)
    refs = {key:'fixture:'+key for key in values}
    records = {key:dict(project='p', version='v', ref=refs[key], value=v) for key,v in values.items()}
    packet = dict(binding=dict(project='p', approval='a', attempt='attempt', version='v', input_hash='input'),
                  references=refs, records=records)
    with patch.object(decision_card, 'read_card', return_value=card):
        result = decision_card.read_evidence_card(None, 'p', 'a', packet)
    assert result['evidence_handoff_option'] is None
    assert not result['evidence_assessment']['authorized_to_execute']
    return result['evidence_assessment']


class EpisodeDeliveryTests(unittest.TestCase):
    def test_boundary(self):
        self.assertIn('以第 3 日记信号，不回溯', SOURCE.read_text(encoding='utf8'))
        rule = dict(scope='fixture:same-episode', unit='连续段', confirm_at=3)
        for prior, current, ref, status, new in [
                (3,4,'synthetic:prior-confirmed','already_confirmed',False),
                (2,3,'synthetic:prior-two','first_confirmed_here',True),
                (None,3,'','unverified',None), (2,3,'','unverified',None)]:
            with self.subTest(status=status, ref=ref):
                row = dict(scope=rule['scope'], prior_length=prior, length_at_open=current,boundary_ref=ref)
                view = assess(episode_rule=rule, boundary_receipt=row)['reason']
                self.assertEqual(view['boundary'], status)
                self.assertIs(view['new_event'], new)

    def test_branch_isolation(self):
        source = SOURCE.read_text(encoding='utf8')
        self.assertIn('A 股仍只保留文本', source)
        self.assertIn('10-22 Meta／SPY', source)
        cn, us = '#case-c-reopen-cards', '#case-c-meta-alphabet-us-results'
        scope = dict(card='Meta 10-22', branches={'A股':cn,'美股':us})
        rows = {cn:dict(card=scope['card'], branch='A股', deliverable='披露文本',limit='不作价格比较'),
                us:dict(card=scope['card'], branch='美股', deliverable='既有同窗与SPY对照',limit='不作因果归因')}
        def read():
            return assess(delivery_scope=scope, delivery_evidence=rows)['reason']['branches']
        original = read()
        self.assertEqual(original['A股']['deliverable'], '披露文本')
        self.assertEqual(original['美股']['deliverable'], '既有同窗与SPY对照')
        for invalid in (us, None):
            scope['branches']['A股'] = invalid
            self.assertEqual(read(), {'A股':{'status':'unverified'},'美股':original['美股']})
        scope['branches']['A股'] = cn
        rows[cn]['card'] = '另一观察卡'
        self.assertEqual(read(), {'A股':{'status':'unverified'},'美股':original['美股']})

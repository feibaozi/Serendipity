import unittest

from app.research_lab import lead_evidence, lead_round, team_disposition as td
from app.research_lab.planning import seal


class DispositionTests(unittest.TestCase):
    def setUp(self):
        ref = 'result.json#/coverage'
        record = dict(project_id='p', approval_id='a', action_key='k', request_hash='r',
                      handoff_hash='h', status='completed', action=dict(kind='review_evidence'),
                      evidence_refs=[ref], note='coverage verified', remaining_question='timestamp unknown',
                      question_resolution='open')
        record['record_hash'] = seal(record)
        evidence = dict(parent_request_hash='r', handoff_hash='h', existing_result=dict(coverage=10),
                        evidence_provenance=dict(project_id='p', approval_id='a', attempt_id='t',
                                                 artifacts={'result.json': 'r1'}))
        catalog = lead_evidence.sources(record, evidence)
        version = catalog['version']
        branches = {}
        for key in ('coverage', 'time'):
            draft = dict(original_text='Assess coverage and alignment', definitions={}, clarification=None,
                         scope=dict(minimum_delivery=[dict(origin='user_explicit', value=key)]))
            worksheet = dict(draft=draft)
            row = (dict(finding=record['note'], open_question='', citations={ref:catalog['refs'][ref]['binding']})
                   if key == 'coverage' else dict(finding='', open_question='timestamp unknown', citations={}))
            branches[key] = dict(worksheet=worksheet, version=version, row=row,
                                 binding=lead_round.branch_binding(key, worksheet, version, row))
        self.round = lead_round.decide(record, evidence, branches)
        self.states = {k:dict(judgment_hash=v['judgment_hash'], required=True, material_hash=seal(k),
                              state='reviewed') for k,v in self.round['branches'].items()}
        self.time = self.states['time']

    def decide(self):
        result = td.decide(self.round, question_version='q1', question='Can we align readings?',
                           minimum_delivery='Verify required branches', branches=self.states)
        self.assertFalse(result['closed'])
        self.assertFalse(result['authorized_to_execute'])
        return result

    def exhaust(self):
        self.time.update(state='exhausted', gap=dict(reason='timestamp unknown', checked='dictionary',
                         alternatives_insufficient='coverage cannot establish alignment',
                         supplement='field definition', provider='source owner', recheck='timestamp meaning'))

    def test_local_gap_then_critical_gap_preserves_independent_findings(self):
        self.exhaust()
        self.time['required'] = False
        local = self.decide()
        self.assertEqual(local['action'], 'limited_delivery')
        self.time['required'] = True
        critical = self.decide()
        self.assertEqual(critical['action'], 'exit_brief')
        self.assertEqual(critical['unmet'], ['time'])
        self.assertEqual(critical['retained']['coverage']['refs'], ['result.json#/coverage'])
        self.assertEqual(critical['gaps']['time']['provider'], 'source owner')
        brief = critical['exit_brief']
        self.assertEqual(brief['findings'], critical['retained'])
        self.assertEqual(set(brief['primary_gaps']), {'time'})
        self.assertEqual(brief['primary_gaps']['time']['tried'], 'dictionary')
        self.assertEqual(brief['primary_gaps']['time']['minimum_supplement'], 'field definition')
        self.assertNotEqual(local['binding'], critical['binding'])

    def test_independent_work_precedes_exit_then_stops_repeated_step(self):
        self.exhaust()
        other = self.states['coverage']
        other.update(state='propose', step=dict(action='verify sampling', expected_difference='test coverage bias'))
        result = self.decide()
        self.assertEqual(result['action'], 'continue')
        other['attempted'] = [result['ready']['coverage']['step_key']]
        result = self.decide()
        self.assertEqual(result['pending']['coverage']['kind'], 'no_progress')
        self.assertEqual(result['ready'], {})
        other['step']['action'] = 'compare separate source'
        self.assertEqual(self.decide()['action'], 'continue')

    def test_unknown_send_and_external_wait_are_not_scientific_exit(self):
        for state in ('reconcile', 'wait'):
            self.time.update(state=state, condition='await bound receipt')
            self.assertEqual(self.decide()['action'], 'wait')
        self.states['coverage'].update(state='propose', step=dict(action='compare', expected_difference='check units'))
        self.assertEqual(set(self.decide()['ready']), {'coverage'})

    def test_question_offered_once(self):
        item = self.round['branches']['time']
        item['suggestion'] = dict(action='ask_user', reason={'question':'Which unit?'})
        self.assertEqual(self.decide()['questions'], {'time':{'question':'Which unit?'}})
        self.assertEqual(self.decide()['action'], 'ask_user')
        item['suggestion'] = None  # lead_round has already offered the question.
        self.assertEqual(self.decide()['action'], 'wait')

    def test_bound_resume_ignores_duplicate_and_marks_late_evidence_for_review_only(self):
        self.exhaust()
        brief = self.decide()
        args = dict(binding=brief['binding'], subject=brief['subject'], question_version='q1',
                    materials=dict(brief['materials']))
        self.assertEqual(td.resume(brief, **args)['action'], 'hold')
        args['materials']['time'] = seal('authoritative definition')
        change = td.resume(brief, **args)
        self.assertEqual(change['review_branches'], ['time'])
        self.assertEqual(change['supersedes'], brief['binding'])
        self.time['material_hash'] = args['materials']['time']
        current = self.decide()
        with self.assertRaises(ValueError):
            td.resume(current, **args)
        args['binding'] = current['binding']
        self.assertEqual(td.resume(current, **args)['review_branches'], [])
        for override in (dict(subject=['other']), dict(question_version='q2'), dict(materials={})):
            with self.assertRaises(ValueError):
                td.resume(current, **(args | override))

    def test_no_known_supplement_and_modified_brief(self):
        self.exhaust()
        self.time['gap'].update(supplement=None, provider=None, recheck=None)
        del self.time['gap']['checked']
        brief = self.decide()
        self.assertEqual(brief['action'], 'exit_brief')
        self.assertIsNone(brief['gaps']['time']['supplement'])
        self.assertEqual(brief['exit_brief']['primary_gaps']['time']['tried'], 'unknown')
        brief['minimum_delivery'] = 'changed target'
        with self.assertRaises(ValueError):
            td.resume(brief, binding=brief['binding'], subject=brief['subject'],
                      question_version='q1', materials=brief['materials'])

    def test_optional_branch_wait_preserves_confirmed_delivery(self):
        self.time.update(required=False, state='wait', condition='await time dictionary')
        decision = self.decide()
        self.assertEqual(decision['action'], 'limited_delivery')
        self.assertEqual(set(decision['pending']), {'time'})
        self.assertEqual(set(decision['retained']), {'coverage'})
        self.assertFalse(decision['unmet'])
        self.assertNotIn('exit_brief', decision)

    def test_rejects_stale_or_incomplete_assessments(self):
        self.exhaust()
        self.time['gap']['provider'] = None
        with self.assertRaises(ValueError):
            self.decide()
        self.time['judgment_hash'] = 'stale'
        self.time['gap']['provider'] = 'owner'
        with self.assertRaises(ValueError):
            self.decide()
        del self.states['time']
        with self.assertRaises(ValueError):
            self.decide()

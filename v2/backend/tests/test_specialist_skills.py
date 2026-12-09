import unittest

from jsonschema import Draft202012Validator

from app.research_lab.specialist_advice import prepare
from app.research_lab.specialist_comparison import lead_packet, lead_probe_messages, messages
from app.research_lab.specialist_pilot import packet, handoff
from app.research_lab.specialist_skills import SKILLS, prepare_skill_messages, read_skill_reply


class SkillTests(unittest.TestCase):
    def setUp(self):
        self.packet = prepare('lead', dict(question_version='one', question='现有证据够吗？',
                              minimum_delivery='区分可读与未知', materials={'report': '旧组口径未核。'}))

    def test_only_selected_instructions_change(self):
        original = messages(self.packet)
        plain = prepare_skill_messages(self.packet)
        result = prepare_skill_messages(self.packet, ['K3'])
        self.assertEqual(original, plain['messages'])
        self.assertEqual(original[1], result['messages'][1])
        self.assertEqual(original[0]['content'] + '\nK3：' + SKILLS['K3'], result['messages'][0]['content'])
        self.assertNotEqual(result['binding'], plain['binding'])
        self.assertEqual(result, prepare_skill_messages(self.packet, ['K3']))

    def test_reject_changed_packet_or_invalid_selection(self):
        for ids in [('K5', 'K5'), ('other',)]:
            with self.assertRaises(ValueError):
                prepare_skill_messages(self.packet, ids)
        self.packet['instruction'] += ' changed'
        with self.assertRaises(ValueError):
            prepare_skill_messages(self.packet)

    def test_role_specific_projection_survives(self):
        task = self.packet['inputs']
        compared = lead_packet(task, [])
        sent = prepare_skill_messages(compared, ['K3'])
        self.assertEqual(lead_probe_messages(compared)[0]['content'] + '\nK3：' + SKILLS['K3'],
                         sent['messages'][0]['content'])
        for role, choices in [('clarification',['K1']), ('challenge',['K4']), ('display',['K4']),
                              ('observer',[]), ('custodian',[])]:
            p = prepare(role, task)
            wire = prepare_skill_messages(p, choices)['messages']
            self.assertTrue(wire[0]['content'].startswith(messages(p)[0]['content']))
            with self.assertRaises(ValueError):
                prepare_skill_messages(p, ['K2'])

    def test_receipt_checks_reservation_wire_and_role_contract(self):
        task = self.packet['inputs']
        p = packet('data', task)
        self.assertIn('"enum":["report"]',prepare_skill_messages(p)['messages'][0]['content'])
        d = dict(observed='只有旧组', refs=['report'], limits=[])
        def read(p, skills, raw, reservation=None, wire=None):
            req = prepare_skill_messages(p, skills)
            return read_skill_reply(p, skills, reserved_binding=reservation or req['binding'],
                                    sent_messages=wire or req['messages'], raw=raw)
        method = read(p, ['K2'], d)['result']
        m = dict(disposition='partial', reason='仅旧组可读', decision_use='新比较另审',
                 method_id=None, pilot=None)
        self.assertFalse(read(method, ['K3'], m)['result']['authorized_to_execute'])
        with self.assertRaises(ValueError):
            read(p, ['K2'], d, reservation=prepare_skill_messages(p)['binding'])
        with self.assertRaises(ValueError):
            read(p, ['K2'], d, wire=messages(p))
        with self.assertRaises(ValueError):
            read(p, ['K2'], dict(d,refs=['unknown']))

    def test_progress_envelope_is_visible_in_each_assigned_role_schema(self):
        task = self.packet['inputs']
        data = packet('data', task)
        method = handoff(data, data['binding'], dict(observed='目录已核', refs=['report'], limits=[]), [])
        roles = [data, method, *(prepare(role, task) for role in
                                 ('clarification', 'challenge', 'display', 'observer', 'custodian'))]
        progress = dict(summary='目录口径已记录', evidence_refs=['report'], unresolved='尚需确认版本用途',
                        next_action='continue', approach='比较记录中已给的版本说明',
                        decision_use='决定当前资料能否支持本轮交付', wait_for=None)
        for p in roles:
            with self.subTest(role=p['role']):
                schema = Draft202012Validator(p['schema'])
                self.assertTrue(schema.is_valid(dict(task_progress=progress)))
                self.assertFalse(schema.is_valid(dict(task_progress=dict(progress, evidence_refs=['foreign']))))
                self.assertFalse(schema.is_valid(dict(task_progress=progress, observed='提前当作交件')))
                request = prepare_skill_messages(p)
                self.assertIn('task_progress', request['messages'][0]['content'])
                self.assertEqual(request, prepare_skill_messages(p))

    def test_progress_cannot_be_collected_as_a_completed_data_opinion(self):
        p = packet('data', self.packet['inputs'])
        request = prepare_skill_messages(p, ['K2'])
        raw = dict(task_progress=dict(summary='已读目录', evidence_refs=['report'], unresolved='需核版本',
                   next_action='continue', approach='检查版本说明', decision_use='决定能否引用', wait_for=None))
        with self.assertRaises(ValueError):
            read_skill_reply(p, ['K2'], reserved_binding=request['binding'], sent_messages=request['messages'], raw=raw)

import unittest

from app.research_lab.question_scope import draft, scope_binding


def explicit(text):
    return dict(origin='user_explicit', value=text, evidence=[dict(turn_id='u', quote=text)])


def proposed(value, rationale):
    return dict(origin='suggested', value=value, rationale=rationale)


def question(target, impact, difference):
    return dict(target=target, impact=impact, difference=difference, question='请确认：'+difference)


def inputs(text, details, ambiguities=(), purpose=None, hypothesis=''):
    c = dict(turns=[dict(turn_id='u', text=text)], required_turns={}, epoch=0)
    p = None
    if purpose:
        unknown = dict(origin='unresolved', value=None)
        p = dict(schema_version='understanding_v2', original_text=text, population=unknown, signal=unknown,
                 outcome=unknown, decision_time=unknown, method_candidate=None, issues=[], narrative=dict(question=text,
                 purpose=purpose, requested_mode='unresolved', evidence=dict(purpose=explicit(text)['evidence'],
                 requested_mode=[]), mechanism_hypothesis=hypothesis))
    return c, dict(binding=scope_binding(c,p), details=details, ambiguities=list(ambiguities)), p


class ScopeCases(unittest.TestCase):
    def test_synchronous_not_causal(self):
        text = '我看的是银行板块整体而不是个股层面，并不一定有明确的先后'
        args = inputs(text, dict(main_period=[proposed('日内','依据此前分时观察')],
                      observation_unit=[proposed('板块的一段走势','统计事件而非个股')],
                      minimum_delivery=[proposed('同段对照','回答有无此消彼长')]),
                      purpose='association', hypothesis='可能是因为存量资金的腾挪')
        r = draft(*args)
        self.assertEqual(r['narrative']['purpose'], 'association')
        self.assertIn('腾挪',r['narrative']['mechanism_hypothesis'])
        self.assertEqual(r['scope']['observation_unit'][0]['origin'],'suggested')
        self.assertIsNone(r['clarification'])
        for impact, role in [('direction','main_period'), ('observation_unit','observation_unit')]:
            args[1]['ambiguities'] = [question(role,impact,'两种读法会改变研究口径')]
            self.assertEqual(draft(*args)['clarification']['impact'],impact)

    def test_background_is_not_outcome(self):
        text = '沿用各自前5个交易日的同钟背景，A股09:31后的走势不当作开盘首跳，美股分开看跳空和盘中表现。'
        r = draft(*inputs(text,dict(background_window=[explicit('前5个交易日的同钟背景')],
                  result_window=[explicit('A股09:31后的走势'),explicit('美股分开看跳空和盘中表现')])))
        self.assertEqual(len(r['scope']['result_window']),2)
        self.assertNotIn('5个交易日',str(r['scope']['result_window']))
        self.assertIsNone(r['scope']['main_period'][0]['value'])

    def test_signal_lookback_not_background(self):
        text = '沿用原5/20日回看、同日上下各10%和后1/5/20日口径'
        c,s,p = inputs(text,dict(result_window=[explicit('后1/5/20日')]),purpose='association')
        p['signal'] = dict(origin='user_explicit', value=dict(kind='other',description='5/20日回看'),
                           evidence=explicit('5/20日回看')['evidence'])
        s['binding'] = scope_binding(c,p)
        r = draft(c,s,p)
        self.assertEqual(r['definitions']['signal'],p['signal'])
        self.assertIsNone(r['scope']['background_window'][0]['value'])
        self.assertEqual(r['scope']['result_window'][0]['value'],'后1/5/20日')

    def test_alternative_deliveries(self):
        text = '可能找出这种现象出现后大涨的概率、或者这种情况出现后出现主力进攻行为就可以了，并不是一定要严格的涨多少或者因果关系。'
        c,s,p = inputs(text,dict(minimum_delivery=[explicit('大涨的概率、或者这种情况出现后出现主力进攻行为')]),
                  [question('background_window','optional_detail','背景如何画'),
                   question('minimum_delivery','minimum_delivery','只能回答其一时优先哪种？')])
        r = draft(c,s,p)
        self.assertEqual(r['clarification']['impact'],'minimum_delivery')
        self.assertIsNone(r['narrative'])
        s['ambiguities'].pop()
        self.assertIsNone(draft(c,s,p)['clarification'])
        s['details']['minimum_delivery'] = [explicit('必须涨停')]
        with self.assertRaises(ValueError):
            draft(c,s,p)

    def test_existing_typed_window_and_stale_binding(self):
        c,s,p = inputs('请比较随后5日收益',{},purpose='association')
        p['outcome'] = dict(origin='suggested', value=dict(kind='price_return',price_basis='adjusted_close',
                            anchor='signal_close',horizon_sessions=5,benchmark=None))
        s['binding'] = scope_binding(c,p)
        row, = draft(c,s,p)['scope']['result_window']
        self.assertEqual((row['source'],row['origin']),('outcome','suggested'))
        self.assertEqual(row['value']['horizon_sessions'],5)
        c['epoch'] += 1
        with self.assertRaises(ValueError):
            draft(c,s,p)

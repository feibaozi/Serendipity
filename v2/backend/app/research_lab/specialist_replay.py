"""Construct one round from a frozen reveal schedule; no transport or expected answers."""
from .planning import canonical, seal


def reveal(case, index, prior):
    if type(index) is not int or not 0 <= index < len(case['rounds']) or len(prior) != index:
        raise ValueError('nonsequential reveal')
    materials = {}
    for row in case['rounds'][:index+1]:
        if materials.keys() & row['add'].keys():
            raise ValueError('source overwritten')
        materials.update(row['add'])
    if index:
        materials['previous_advice'] = canonical([
            {'action': r['next_step'], 'pending': r['open_question'], 'reason': r['reason']}
            for r in prior])
    return dict(question_version=seal([case['case'],case['rounds'][index]['version'],
                                      case['question'],materials]),
                question=case['question'],minimum_delivery='区分可交付、未决和本轮下一步，不执行研究。',
                materials=materials)

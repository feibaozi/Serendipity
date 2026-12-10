"""Candidate-only recall channels; absence is never a frozen negative decision."""
from copy import deepcopy
import hashlib
import json
import re

import numpy as np

from app.news_policy.embeddings import MODEL_REVISION, news_embedder
from app.news_policy.event_profile import retrieval_inputs
from app.object_graph.views import active_sources, retrieval_facets
from app.shared.llm.observation import emit


def _pattern(term):
    escaped = re.escape(term)
    return (r'(?<![A-Za-z0-9_])' + escaped + r'(?![A-Za-z0-9_])'
            if re.search(r'[A-Za-z0-9]', term) else escaped)


def _noun_phrases(tagger, text):
    group, result = [], []
    for token in tagger(text):
        if token.flag.startswith('n') or token.flag == 'eng':
            group.append(token.word)
        elif group:
            result.append(''.join(group))
            group = []
    if group:
        result.append(''.join(group))
    return sorted({phrase for phrase in result if len(phrase) >= 2})


def _matrix(values, rows, dimensions=None):
    matrix = np.asarray(values, dtype=np.float32)
    if (matrix.ndim != 2 or matrix.shape[0] != rows or matrix.shape[1] == 0
            or (dimensions is not None and matrix.shape[1] != dimensions)
            or not np.isfinite(matrix).all()
            or not np.allclose(np.linalg.norm(matrix, axis=1), 1, atol=.002)):
        raise ValueError('invalid_recall_embeddings')
    return matrix


class TargetedRecall:
    """A frozen snapshot, with supplied facet vectors and a POS tokenizer.

    This object owns neither database connections nor model persistence. It accepts
    full standard profiles, not a lossy judgment subset. Callers reuse their existing
    facet-vector cache; query encoding uses the same local model revision.
    """

    def __init__(self, profiles, facet_vectors, *, model_revision, tagger):
        if model_revision != MODEL_REVISION or not profiles:
            raise ValueError('recall_revision_or_scope_invalid')
        self._profiles = deepcopy(dict(sorted(profiles.items())))
        self._facets, self._terms = [], {}
        for oid, profile in self._profiles.items():
            if profile['identity']['object_id'] != oid or 'source_status' not in profile:
                raise ValueError('recall_profile_identity_or_source_state_invalid')
            self._facets.extend(retrieval_facets(profile))
            terms = []
            for name in sorted({profile['identity']['name'], *profile['identity']['aliases']}):
                if len(name.strip()) >= 2:
                    terms.append({'channel':'name','term':name,'claim_ids':[]})
            for claim in profile['claims']:
                if (claim['stance'] != 'affirmed' or claim['aspect'] in {'boundary','unknown'}
                        or not active_sources(profile,claim)):
                    continue
                for phrase in _noun_phrases(tagger,claim['value']):
                    terms.append({'channel':'business','term':phrase,'claim_ids':[claim['claim_id']],
                                  'scope':claim['scope'],'conditions':claim['conditions']})
            self._terms[oid] = terms
        if any(f['facet_hash'] not in facet_vectors for f in self._facets):
            raise ValueError('recall_facet_vectors_incomplete')
        self._vectors = _matrix([facet_vectors[f['facet_hash']] for f in self._facets],len(self._facets))
        self.index_hash = hashlib.sha256(json.dumps(
            {'profiles':self._profiles,'revision':model_revision,'vectors':self._vectors.tolist()},
            ensure_ascii=False,sort_keys=True).encode()).hexdigest()

    def validate_profiles(self, profiles):
        if profiles != self._profiles:
            raise ValueError('recall_profile_scope_mismatch')

    def recall(self, material, profile, *, encoder=None):
        inputs = retrieval_inputs(material,profile)
        if hashlib.sha256(material['text'].encode()).hexdigest() != material['content_sha256']:
            raise ValueError('source_content_changed')
        for span in material['spans'].values():
            if material['text'][span['start']:span['end']] != span['text']:
                raise ValueError('source_span_changed')
        hits = {}
        for oid, terms in self._terms.items():
            for term in terms:
                for sid, span in material['spans'].items():
                    for match in re.finditer(_pattern(term['term']),span['text'],re.IGNORECASE):
                        hits.setdefault(oid,[]).append({**deepcopy(term),'unit_id':'raw:'+sid,
                            'quote':{'start':span['start']+match.start(),'end':span['start']+match.end(),
                                     'text':match.group()},'evidence_ids':[sid]})
        units = [unit for unit in inputs['units'] if unit['kind'] == 'raw']
        # Preserve the previously validated event query, including status/conditions.
        units += [{'unit_id':'event:'+event['event_id'],'kind':'interpreted_event',
                   'text':json.dumps({k:event[k] for k in ('actors','action_text','objects','mode',
                        'negated','condition_text','claim')},ensure_ascii=False),
                   'evidence_ids':event['evidence_ids']} for event in (profile['events'] if profile else [])]
        errors = []
        try:
            texts = list(dict.fromkeys(unit['text'] for unit in units))
            vectors = _matrix((encoder or news_embedder).encode(texts,query=True),len(texts),self._vectors.shape[1])
            scores = vectors @ self._vectors.T
            by_text = {text:i for i,text in enumerate(texts)}
            best = {}
            for unit in units:
                channel = 'vector_event' if unit['kind'] == 'interpreted_event' else 'vector_raw'
                for j, facet in enumerate(self._facets):
                    score = float(scores[by_text[unit['text']],j])
                    if score < .50:
                        continue
                    key = (facet['object_id'],channel)
                    if key not in best or score > best[key]['similarity']:
                        best[key] = {'channel':channel,'similarity':score,'unit_id':unit['unit_id'],
                            'query_text':unit['text'],'evidence_ids':unit['evidence_ids'],
                            'facet_id':facet['facet_id'],'claim_ids':facet['claim_ids']}
            for (oid,_), hit in best.items():
                hits.setdefault(oid,[]).append(hit)
        except (ValueError,RuntimeError,OSError) as exc:
            errors.append({'channel':'vector','error':type(exc).__name__+': '+str(exc)[:300]})
        # These are logical channel outcomes, not four concurrent worker lanes.
        for channel in ('name','business','vector_raw','vector_event'):
            emit('recall:'+channel,'recall_channel','returned',channel=channel,
                 outcome=('not_applicable' if channel=='vector_event' and not any(u['kind']=='interpreted_event' for u in units)
                          else 'partial' if errors and channel.startswith('vector') else 'complete'))
        return {'news_id':material['material_id'],'material_content_sha256':material['content_sha256'],
                'index_hash':self.index_hash,'model_revision':MODEL_REVISION,'threshold':.50,
                'entry_ids':sorted(hits),'candidates':dict(sorted(hits.items())),
                'retrieval_status':'partial' if errors else 'complete','errors':errors,
                'coverage_complete':False,'meaning':'candidate_union_not_relation_or_cleanup_authorization'}


def propose_market_drivers(material, catalog):
    """Exact declared names/aliases in raw text, not eligibility or a semantic gate."""
    proposals = []
    for driver in catalog.drivers:
        evidence = []
        for alias in sorted({driver.object.name, *driver.object.aliases}):
            pattern = re.escape(alias)
            if re.search(r'[A-Za-z0-9]', alias):
                pattern = r'(?<![A-Za-z0-9_])' + pattern + r'(?![A-Za-z0-9_])'
            for sid, span in material['spans'].items():
                if material['text'][span['start']:span['end']] != span['text']:
                    raise ValueError('source_span_changed')
                for match in re.finditer(pattern, span['text'], re.IGNORECASE):
                    evidence.append({'alias':alias,'unit_id':'raw:'+sid,
                        'start':span['start']+match.start(),'end':span['start']+match.end(),
                        'text':match.group()})
        if evidence:
            proposals.append({'driver_key':driver.key,'channel':'exact_driver_mention',
                              'decision':'proposal_only','evidence':evidence})
    return {'news_id':material['material_id'],'material_content_sha256':material['content_sha256'],
            'proposals':sorted(proposals,key=lambda p:p['driver_key']), 'coverage_complete':False}

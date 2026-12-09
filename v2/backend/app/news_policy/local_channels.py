"""Per-article local retrieval, not a second semantic classifier."""
from copy import deepcopy
import numpy as np

from app.news_policy.embeddings import news_embedder
from app.news_policy.event_profile_store import get_profile


class LocalChannels:
    def __init__(self, index, *, encoder=None):
        self.index, self.encoder = index, encoder or news_embedder
        self.current = None
        self.events, self.vectors = {}, {}

    def encode(self, texts, *, query):
        if not query: raise ValueError('local_queries_only')
        missing = list(dict.fromkeys(text for text in texts if text not in self.vectors))
        if missing:
            values = np.asarray(self.encoder.encode(missing, query=True),dtype=np.float32)
            if values.ndim != 2 or len(values) != len(missing) or not np.isfinite(values).all():
                raise ValueError('invalid_local_query_vectors')
            self.vectors.update(zip(missing, values, strict=True))
        return np.asarray([self.vectors[text] for text in texts], dtype=np.float32)

    def prepare(self, conn, news_id):
        record = get_profile(conn, news_id)
        if record is None or record['status'] != 'succeeded':
            raise ValueError('frozen_source_required')
        key = (news_id, record['input_hash'], self.index.index_hash)
        if self.current == key: return
        self.current, self.events, self.vectors = None, {}, {}
        profile, material = record['profile'], record['material']
        for event in profile['events'] or [{'event_id':'source_context'}]:
            local = deepcopy(profile)
            local['events'] = [event] if profile['events'] else []
            result = self.index.recall(material, local, encoder=self)
            if result['retrieval_status'] != 'complete':
                raise ValueError('incomplete_local_channels')
            self.events[event['event_id']] = result
        self.current = key

    def view(self, packet, object_id):
        result = self.events[packet['event']['event_id']]
        hits = deepcopy(result.get('candidates',{}).get(object_id,[]))
        return {'object_id':object_id, 'index_hash':self.index.index_hash,
            'channels':{channel:{'status':'hit' if any(h['channel']==channel for h in hits) else 'no_hit',
                'hits':[hit for hit in hits if hit['channel']==channel]}
                for channel in ('name','business','vector_raw','vector_event')},
            'scope':'raw cues cover article; vector_event covers current frozen event',
            'meaning':'retrieval cues only; no_hit is not exclude, score is not probability'}

    def evidence(self, packet):
        result = {'target':self.view(packet,packet['target_id']),
                  'policy':'Do not gate on lexical/vector misses; judge the current event and registered mechanism.'}
        if packet['operation'] == 'edge':
            result.update(source=self.view(packet,packet['edge']['source']),
                network={'status':'registered_relation_not_event_confirmation','edge':deepcopy(packet['edge'])})
        return result

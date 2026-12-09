"""Trusted local adoption of an audited description receipt, never a model call."""
import json
from pathlib import Path
import sqlite3

from .assets import _file
from .data_catalogue import read_description_admission
from .planning import canonical,digest,seal
from .understanding_v2 import DescriptionProposal,compile_proposal
from .understanding_v2_channel import PROTOCOL

ORIGIN='archived_description_receipt_v1'


def validate_handoff(document,session,source_hash,facts,owner):
    """Revalidate self-contained evidence on preview/confirmation; no file writes."""
    if document.get('origin')!=ORIGIN:raise ValueError('unsupported receipt origin')
    h=document['handoff']
    if h['handoff_hash']!=seal({k:v for k,v in h.items() if k!='handoff_hash'}):
        raise ValueError('handoff integrity failure')
    if h['imported_by']!=owner:raise PermissionError('handoff belongs to another operator')
    packet,receipt,grant=h['packet'],h['receipt'],h['grant']
    if (h['source_hash']!=source_hash or packet['capability_ref']!=seal(facts) or
        packet['original_text']!=session['original_text'] or session['answers'] or session['epoch']!=0 or
        packet['context']!=dict(turns=[dict(turn_id='t0',text=session['original_text'])],required_turns={},epoch=0) or
        packet['previous_understanding'] is not None or 'previous_questions' in packet):raise ValueError('source or dialogue changed')
    if (grant['approved_by']!=owner or grant['mode']!='live' or not grant['external_allowed'] or not h['grant_revoked'] or
        grant['protocol_id']!=PROTOCOL.protocol_id or grant['purpose']!=PROTOCOL.purpose or
        grant['packet_hash']!=PROTOCOL.packet_hash(packet) or grant['prompt_hash']!=seal(PROTOCOL.prompt)):
        raise ValueError('archived authorization binding mismatch')
    if (receipt['mode']!='live' or receipt['status']!='returned' or receipt['finish_reason']!='stop' or
        receipt['budget_breach'] or receipt['request_key']!=h['request_key']):
        raise ValueError('successful receipt required')
    parsed=PROTOCOL.parse_response(receipt['content'],packet)
    if parsed!=receipt['understanding'] or parsed!=document['understanding']:
        raise ValueError('archived answer mismatch')
    DescriptionProposal.model_validate(parsed)
    compiled=compile_proposal(parsed,packet['context'],facts)
    if compiled['status']!='ready_for_confirmation' or compiled['approved'] or compiled['execution_started']:
        raise ValueError('description not ready for handoff')
    return packet,dict(origin=ORIGIN,handoff_hash=h['handoff_hash'],archive_sha256=h['archive_sha256'],
        grant_id=grant['grant_id'],request_key=h['request_key'],packet_hash=grant['packet_hash'],
        receipt_hash=seal(receipt),imported_by=owner,registration_ref=h['registration_ref'])


def adopt_description_receipt(flow,archive,*,expected_archive_sha256,expected_source_hash,dataset_id):
    """Local administrator operation. No browser path input, grant replay or approval."""
    archive=Path(archive).resolve()
    def read(name):
        path=_file(archive,name)
        if path.stat().st_size>4*1024**2:raise ValueError('receipt metadata too large')
        return json.loads(path.read_bytes())
    db=_file(archive,'isolated-metadata.sqlite')
    if digest(db)!=expected_archive_sha256 or read('summary.json')['archive_sqlite_sha256']!=expected_archive_sha256:
        raise ValueError('archive fingerprint changed')
    attempt=read('D01-attempt.json');packet=read('D01-packet.json');result=read('D01-result.json')
    frozen=read('freeze.json');review=read('D01-review.json')
    if review['severe_stop'] or not review['status'].startswith('pass'):raise ValueError('receipt not accepted')
    with sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1',uri=True) as c:
        c.execute('PRAGMA query_only=ON')
        g=c.execute('SELECT document,revoked FROM model_grants WHERE grant_id=?',(attempt['grant_id'],)).fetchone()
        r=c.execute('SELECT input_document,result FROM model_receipts WHERE grant_id=? AND request_key=?',
            (attempt['grant_id'],attempt['request_key'])).fetchone()
    if g is None or r is None or not g[1]:raise ValueError('closed archived grant and receipt required')
    grant=json.loads(g[0]);receipt=json.loads(r[1])
    if (json.loads(r[0])!=packet or receipt!=result['receipt'] or grant['grant_id']!=attempt['grant_id'] or
        grant['packet_hash']!=attempt['packet_hash'] or digest(db)!=expected_archive_sha256):
        raise ValueError('archive receipt mismatch')
    source=flow._source(dataset_id)
    if seal(source.model_dump())!=expected_source_hash or frozen['source_hash']!=expected_source_hash:
        raise ValueError('source fingerprint changed')
    if source.external_allowed or not source.research_allowed or source.sha256!=frozen['snapshot_sha256']:
        raise ValueError('local research source required')
    with flow.ws.connection(readonly=True) as c:
        row=c.execute('SELECT source_hash,document FROM flow_v2_facts WHERE dataset_id=?',(dataset_id,)).fetchone()
    if row is None or row['source_hash']!=expected_source_hash:raise ValueError('data facts changed')
    facts=json.loads(row['document']);admission=read_description_admission(flow.ws.root,dataset_id)
    if (packet['capability_ref']!=frozen['capability_ref'] or packet['capability_ref']!=seal(facts) or
        not admission['ready'] or admission['registration_ref']!=frozen['registration_sha256']):
        raise ValueError('registered capability changed')
    h=dict(source_hash=expected_source_hash,registration_ref=admission['registration_ref'],
        packet=packet,receipt=receipt,grant=grant,grant_revoked=True,request_key=attempt['request_key'],
        archive_sha256=expected_archive_sha256,imported_by=flow.owner)
    h['handoff_hash']=seal(h)
    document=dict(origin=ORIGIN,understanding=receipt['understanding'],handoff=h)
    project=seal(dict(origin=ORIGIN,handoff_hash=h['handoff_hash'],dataset_id=dataset_id))[:32]
    proposal=seal(dict(project=project,handoff_hash=h['handoff_hash']))[:32]
    session=dict(project_id=project,original_text=packet['original_text'],dataset_id=dataset_id,
        epoch=0,answers=[],status='proposal_ready',proposal_id=proposal,plan=None)
    validate_handoff(document,session,expected_source_hash,facts,flow.owner)
    with flow._write(),flow.ws.connection() as c:
        old=c.execute('SELECT owner,document FROM flow_sessions WHERE project_id=?',(project,)).fetchone()
        if old:
            s=json.loads(old['document'])
            row=c.execute('SELECT document FROM flow_proposals WHERE project_id=? AND proposal_id=?',(project,proposal)).fetchone()
            if (old['owner']!=flow.owner or any(s[k]!=session[k] for k in ['original_text','dataset_id','epoch','answers','proposal_id']) or
                row is None or json.loads(row['document'])!=document):raise ValueError('existing handoff changed')
        else:
            c.execute('INSERT INTO projects VALUES (?,0)',(project,))
            c.execute('INSERT INTO flow_sessions VALUES (?,?,?)',(project,flow.owner,canonical(session)))
            c.execute('INSERT INTO flow_proposals VALUES (?,?,?,?,?)',(proposal,project,0,expected_source_hash,canonical(document)))
    return dict(project_id=project,proposal_id=proposal,epoch=0,handoff_hash=h['handoff_hash'])
